#!/usr/bin/env python3
"""Disassemble resolved static initializer targets and summarize call edges.

The report contains function addresses, sizes, branch counts, and direct-call
targets only. It does not upload disassembly or executable bytes.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

try:
    from .audit_initializer_targets import TARGETS, write_json_report
    from .trace_release_startup import inspect_chained_fixup
except ImportError:  # direct script execution
    from audit_initializer_targets import TARGETS, write_json_report
    from trace_release_startup import inspect_chained_fixup

ROOT = Path(__file__).resolve().parents[1]
import bisect
import struct

LC_SEGMENT_64 = 0x19
LC_SYMTAB = 0x2
LC_DYSYMTAB = 0xB
N_STAB = 0xE0
N_TYPE = 0x0E
N_SECT = 0x0E


def parse_macho_symbols(raw: bytes) -> tuple[list[dict], list[dict], list[str], list[int]]:
    """Read Mach-O sections, nlist_64 symbols, and indirect-symbol table."""
    if len(raw) < 32:
        raise ValueError("truncated Mach-O header")
    magic, cputype = struct.unpack_from("<Ii", raw, 0)
    if magic != 0xFEEDFACF or cputype != 0x0100000C:
        raise ValueError("expected thin little-endian arm64 Mach-O")
    ncmds = struct.unpack_from("<I", raw, 16)[0]
    offset, sections, symtab, dysymtab = 32, [], None, None
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", raw, offset)
        if cmdsize < 8 or offset + cmdsize > len(raw):
            raise ValueError("malformed load command")
        if cmd == LC_SEGMENT_64:
            segname = raw[offset+8:offset+24].split(b"\0",1)[0].decode("ascii","replace")
            nsects = struct.unpack_from("<I",raw,offset+64)[0]
            initprot = struct.unpack_from("<i",raw,offset+60)[0]
            pos = offset+72
            for _ in range(nsects):
                fields=struct.unpack_from("<16s16sQQIIIIIIII",raw,pos)
                sections.append({"segment":fields[1].split(b"\0",1)[0].decode("ascii","replace") or segname,
                    "section":fields[0].split(b"\0",1)[0].decode("ascii","replace"),
                    "start":fields[2],"end":fields[2]+fields[3],"offset":fields[4],
                    "flags":fields[8],"reserved1":fields[9],"reserved2":fields[10],
                    "executable_segment":bool(initprot & 0x4)})
                pos += 80
        elif cmd == LC_SYMTAB:
            symtab=struct.unpack_from("<IIII",raw,offset+8)
        elif cmd == LC_DYSYMTAB:
            dysymtab=struct.unpack_from("<18I",raw,offset+8)
        offset += cmdsize
    symbols, names = [], []
    if symtab:
        symoff,nsyms,stroff,strsize=symtab
        if symoff+nsyms*16>len(raw) or stroff+strsize>len(raw):
            raise ValueError("symbol table extends beyond Mach-O file")
        strings=raw[stroff:stroff+strsize]
        for i in range(nsyms):
            strx,n_type,n_sect,n_desc,value=struct.unpack_from("<IBBHQ",raw,symoff+i*16)
            name=""
            if strx<len(strings):
                stop=strings.find(b"\0",strx)
                name=strings[strx:stop if stop>=0 else len(strings)].decode("utf-8","replace")
            names.append(name)
            if name and not(n_type & N_STAB) and (n_type & N_TYPE)==N_SECT and value:
                symbols.append({"address":value,"name":name,"section_index":n_sect})
    symbols.sort(key=lambda x:x["address"])
    indirect=[]
    if dysymtab:
        ind_off,ind_count=dysymtab[12],dysymtab[13]
        if ind_off+ind_count*4>len(raw):
            raise ValueError("indirect symbol table extends beyond Mach-O file")
        if ind_count:
            indirect=list(struct.unpack_from(f"<{ind_count}I",raw,ind_off))
    return sections,symbols,names,indirect

def resolve_call_target(address: str, sections: list[dict], symbols: list[dict],
                        symbol_names: list[str], indirect_symbols: list[int]) -> dict:
    """Resolve section, indirect stub import, and nearby defined symbol."""
    value=int(address,0)
    section=next((x for x in sections if x["start"]<=value<x["end"]),None)
    stub_import,stub_index=None,None
    if section and (section["flags"] & 0xFF)==0x8 and section["reserved2"]:
        slot=(value-section["start"])//section["reserved2"]
        candidate=section["reserved1"]+slot
        if candidate<len(indirect_symbols):
            symbol_index=indirect_symbols[candidate]
            if not(symbol_index & 0xC0000000) and symbol_index<len(symbol_names):
                stub_import=symbol_names[symbol_index] or None
                stub_index=candidate
    symbol=None
    if symbols:
        addresses=[x["address"] for x in symbols]
        index=bisect.bisect_right(addresses,value)-1
        symbol=symbols[index] if index>=0 else None
    distance=value-symbol["address"] if symbol else None
    if section and section["section"] in ("__stubs","__objc_stubs","__auth_stubs"):
        symbol,distance=None,None
    elif distance is not None and distance>0x10000:
        symbol,distance=None,None
    return {"address":address,
        "section":(section["segment"]+","+section["section"]) if section else None,
        "executable_segment":section["executable_segment"] if section else None,
        "stub_import_symbol":stub_import,"stub_indirect_index":stub_index,
        "nearest_symbol":symbol["name"] if symbol else None,
        "nearest_symbol_address":hex(symbol["address"]) if symbol else None,
        "offset_from_nearest_symbol":distance}


ADRP_SLOT_RE = re.compile(r"\badrp\s+(x\d+),.*;\s*(0x[0-9a-fA-F]+)")
LDR_SLOT_RE = re.compile(r"\bldr\s+(x\d+),\s*\[\s*(x\d+)(?:,\s*#(0x[0-9a-fA-F]+|\d+))?\s*\]")


def _instruction_assembly(text: str) -> str:
    if "\t" in text:
        columns = text.split("\t")
        return " ".join(columns[-2:]).strip()
    return re.sub(r"^(?:[0-9a-fA-F]{2}\s+){4}", "", text).strip()


def _instruction_writes_register(text: str, register: str) -> bool:
    assembly = _instruction_assembly(text)
    match = re.match(r"([a-zA-Z0-9.]+)\s+(.*)", assembly)
    if not match:
        return False
    mnemonic, operands = match.groups()
    destinations = [part.strip() for part in operands.split(",")[:2]]
    if mnemonic.lower() not in ("ldp", "ldpsw"):
        destinations = destinations[:1]
    return register in destinations


def find_global_pointer_slot(site: dict) -> int | None:
    """Resolve only a direct ADRP -> LDR slot chain feeding the final BLR register."""
    operand = site.get("operand", "").strip()
    if not re.fullmatch(r"x\d+", operand):
        return None
    before = site.get("context_before", [])
    last_writer = None
    for index in range(len(before) - 1, -1, -1):
        if _instruction_writes_register(before[index].get("text", ""), operand):
            last_writer = index
            break
    if last_writer is None:
        return None
    load = LDR_SLOT_RE.search(before[last_writer].get("text", ""))
    if not load or load.group(1) != operand or load.group(2) != operand:
        return None
    displacement = int(load.group(3), 0) if load.group(3) else 0
    for index in range(last_writer - 1, -1, -1):
        text = before[index].get("text", "")
        adrp = ADRP_SLOT_RE.search(text)
        if adrp and adrp.group(1) == operand:
            return int(adrp.group(2), 16) + displacement
        if _instruction_writes_register(text, operand):
            return None
    return None

def annotate_indirect_global_slots(record: dict, image: Path) -> None:
    """Attach chained-fixup identity for indirect branches loaded from a global slot."""
    for site in record.get("indirect_branch_sites", []):
        slot = find_global_pointer_slot(site)
        if slot is None:
            continue
        site["global_slot_vm_address"] = hex(slot)
        try:
            site["global_slot_fixup"] = inspect_chained_fixup(image, slot)
        except (RuntimeError, ValueError, struct.error) as exc:
            site["global_slot_fixup"] = {"found": False, "reason": str(exc)}


DISASSEMBLER = ROOT / "scripts" / "disassemble_macho_functions.py"
HEADER_RE = re.compile(
    r"^## (0x[0-9a-fA-F]+) \((function|window)=(0x[0-9a-fA-F]+), size=(\d+)\)$"
)
ADDRESS_RE = re.compile(r"^\s*(?:0x)?([0-9a-fA-F]{4,16}):\s*(.*)$")
CALL_RE = re.compile(r"\b(bl|blr|br)\s+([^,;]+)", re.IGNORECASE)
DIRECT_TARGET_RE = re.compile(r"(?:#?)(0x[0-9a-fA-F]+)")


def parse_disassembly_output(output: str, requested: list[str]) -> list[dict]:
    """Summarize each requested target's containing function or fallback window."""
    records = []
    current = None
    by_target = {}
    recent_instructions = []
    pending_indirect = []
    for line in output.splitlines():
        header = HEADER_RE.match(line.strip())
        if header:
            target, kind, start, size = header.groups()
            recent_instructions = []
            pending_indirect = []
            current = {
                "target": target.lower(),
                "resolution": kind,
                "function_start": start.lower() if kind == "function" else None,
                "window_start": start.lower() if kind == "window" else None,
                "size_bytes": int(size),
                "instruction_count": 0,
                "bl_count": 0,
                "blr_count": 0,
                "br_count": 0,
                "direct_call_targets": [],
                "indirect_branch_sites": [],
                "instructions": [],
            }
            records.append(current)
            by_target[current["target"]] = current
            continue
        if current is None:
            continue
        match = ADDRESS_RE.match(line)
        if not match:
            continue
        current["instruction_count"] += 1
        assembly = match.group(2)
        instruction = {"address": "0x" + match.group(1).lower().removeprefix("0x"), "text": assembly.strip()}
        current["instructions"].append(instruction)
        for pending in pending_indirect:
            if len(pending["context_after"]) < 4:
                pending["context_after"].append(instruction)
        pending_indirect = [pending for pending in pending_indirect if len(pending["context_after"]) < 4]
        columns = assembly.split("\t")
        if len(columns) >= 2:
            assembly = " ".join(columns[-2:])
        call = CALL_RE.search(assembly)
        if not call:
            recent_instructions.append(instruction)
            if len(recent_instructions) > 8:
                recent_instructions.pop(0)
            continue
        mnemonic, operand = call.groups()
        mnemonic = mnemonic.lower()
        current[mnemonic + "_count"] += 1
        if mnemonic in ("blr", "br"):
            site = {
                "instruction_address": instruction["address"],
                "mnemonic": mnemonic,
                "operand": operand.strip(),
                "context_before": list(recent_instructions[-8:]),
                "context_after": [],
            }
            current["indirect_branch_sites"].append(site)
            pending_indirect.append(site)
        recent_instructions.append(instruction)
        if len(recent_instructions) > 8:
            recent_instructions.pop(0)
        if mnemonic == "bl":
            target_match = DIRECT_TARGET_RE.search(operand)
            if target_match:
                value = "0x" + format(int(target_match.group(1), 16), "x")
                if value not in current["direct_call_targets"]:
                    current["direct_call_targets"].append(value)
    for target in requested:
        normalized = "0x" + format(int(target, 0), "x")
        if normalized not in by_target:
            records.append({
                "target": normalized,
                "resolution": "unresolved",
                "function_start": None,
                "window_start": None,
                "size_bytes": 0,
                "instruction_count": 0,
                "bl_count": 0,
                "blr_count": 0,
                "br_count": 0,
                "direct_call_targets": [],
            })
    records.sort(key=lambda item: int(item["target"], 16))
    return records


def audit_image(label: str, image: Path, targets: list[str], objdump: str) -> list[dict]:
    if not targets:
        return []
    command = [
        sys.executable, str(DISASSEMBLER), str(image), *targets,
        "--objdump", objdump, "--max-bytes", "32768",
        "--containing-function", "--fallback-window", "128",
    ]
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=900)
    if result.returncode:
        raise RuntimeError(f"initializer disassembly failed for {label}")
    records = parse_disassembly_output(result.stdout, targets)
    sections, symbols, symbol_names, indirect_symbols = parse_macho_symbols(image.read_bytes())
    for record in records:
        annotate_indirect_global_slots(record, image)
        record["direct_call_edges"] = [resolve_call_target(target, sections, symbols, symbol_names, indirect_symbols) for target in record["direct_call_targets"]]
    if records and not any(record["instruction_count"] for record in records):
        raise RuntimeError(f"no instruction lines recognized for {label}; refusing empty call-edge report")
    for record in records:
        record["image"] = label
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ipa", required=True, type=Path)
    parser.add_argument("--initializer-json", required=True, type=Path)
    parser.add_argument("--objdump", required=True)
    parser.add_argument("--json", required=True, type=Path)
    args = parser.parse_args()

    init_report = json.loads(args.initializer_json.read_text(encoding="utf-8"))
    targets_by_image = {}
    for item in init_report["images"]:
        targets_by_image[item["image"]] = [
            row["target"] for row in item["initializers"]
            if row.get("status") == "resolved-text" and row.get("target")
        ]

    report = {
        "scope": "Static disassembly summary for resolved initializer targets; not runtime reachability proof.",
        "images": [],
    }
    with tempfile.TemporaryDirectory(prefix="initializer-code-") as temp:
        with zipfile.ZipFile(args.ipa) as archive:
            names = set(archive.namelist())
            for label in ("core", "platform"):
                member = TARGETS[label]
                if member not in names:
                    raise RuntimeError(f"required Mach-O image missing: {member}")
                image = Path(temp) / label
                image.write_bytes(archive.read(member))
                records = audit_image(label, image, targets_by_image.get(label, []), args.objdump)
                local_targets = sorted({
                    edge["address"]
                    for record in records
                    for edge in record.get("direct_call_edges", [])
                    if edge.get("section") == "__TEXT,__text"
                }, key=lambda value: int(value, 0))
                local_records = (
                    audit_image(label + "_local_callees", image, local_targets, args.objdump)
                    if local_targets else []
                )
                report["images"].append({
                    "image": label,
                    "requested_target_count": len(targets_by_image.get(label, [])),
                    "function_or_window_count": sum(r["resolution"] != "unresolved" for r in records),
                    "initializer_targets": records,
                    "local_callee_target_count": len(local_targets),
                    "local_callee_function_count": sum(r["resolution"] != "unresolved" for r in local_records),
                    "local_callees": local_records,
                })

    for item in report["images"]:
        resolved = item["function_or_window_count"]
        total = item["requested_target_count"]
        direct = sum(len(row["direct_call_targets"]) for row in item["initializer_targets"])
        indirect = sum(row["blr_count"] + row["br_count"] for row in item["initializer_targets"])
        local_count = item.get("local_callee_target_count", 0)
        local_bl = sum(row["bl_count"] for row in item.get("local_callees", []))
        local_indirect = sum(row["blr_count"] + row["br_count"] for row in item.get("local_callees", []))
        print(f'[{item["image"]}] targets={total} disassembled={resolved} direct_edges={direct} indirect_branches={indirect} local_callees={local_count} local_BL={local_bl} local_indirect={local_indirect}')
    write_json_report(report, args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
