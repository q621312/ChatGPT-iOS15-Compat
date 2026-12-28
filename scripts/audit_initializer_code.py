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
except ImportError:  # direct script execution
    from audit_initializer_targets import TARGETS, write_json_report

ROOT = Path(__file__).resolve().parents[1]
import bisect
import struct

LC_SEGMENT_64 = 0x19
LC_SYMTAB = 0x2
N_STAB = 0xE0
N_TYPE = 0x0E
N_SECT = 0x0E


def parse_macho_symbols(raw: bytes) -> tuple[list[dict], list[dict]]:
    """Read Mach-O section ranges and nlist_64 symbols without external parsers."""
    if len(raw) < 32:
        raise ValueError("truncated Mach-O header")
    magic, cputype = struct.unpack_from("<Ii", raw, 0)
    if magic != 0xFEEDFACF or cputype != 0x0100000C:
        raise ValueError("expected thin little-endian arm64 Mach-O")
    ncmds = struct.unpack_from("<I", raw, 16)[0]
    offset = 32
    sections = []
    symtab = None
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", raw, offset)
        if cmdsize < 8 or offset + cmdsize > len(raw):
            raise ValueError("malformed load command")
        if cmd == LC_SEGMENT_64:
            segname = raw[offset + 8:offset + 24].split(b"\\0", 1)[0].decode("ascii", "replace")
            nsects = struct.unpack_from("<I", raw, offset + 64)[0]
            initprot = struct.unpack_from("<i", raw, offset + 60)[0]
            section_offset = offset + 72
            for _section in range(nsects):
                fields = struct.unpack_from("<16s16sQQIIIIIIII", raw, section_offset)
                sectname = fields[0].split(b"\\0", 1)[0].decode("ascii", "replace")
                section_segname = fields[1].split(b"\\0", 1)[0].decode("ascii", "replace")
                sections.append({
                    "segment": section_segname or segname,
                    "section": sectname,
                    "start": fields[2],
                    "end": fields[2] + fields[3],
                    "executable_segment": bool(initprot & 0x4),
                })
                section_offset += 80
        elif cmd == LC_SYMTAB:
            symtab = struct.unpack_from("<IIII", raw, offset + 8)
        offset += cmdsize
    symbols = []
    if symtab:
        symoff, nsyms, stroff, strsize = symtab
        if symoff + nsyms * 16 > len(raw) or stroff + strsize > len(raw):
            raise ValueError("symbol table extends beyond Mach-O file")
        strings = raw[stroff:stroff + strsize]
        for index in range(nsyms):
            strx, n_type, n_sect, n_desc, value = struct.unpack_from("<IBBHQ", raw, symoff + index * 16)
            if n_type & N_STAB or (n_type & N_TYPE) != N_SECT or not value or strx >= len(strings):
                continue
            end = strings.find(b"\\0", strx)
            if end < 0:
                end = len(strings)
            name = strings[strx:end].decode("utf-8", "replace")
            if name:
                symbols.append({"address": value, "name": name, "section_index": n_sect})
    symbols.sort(key=lambda item: item["address"])
    return sections, symbols


def resolve_call_target(address: str, sections: list[dict], symbols: list[dict]) -> dict:
    """Resolve a branch target to its containing section and nearest preceding symbol."""
    value = int(address, 0)
    section = next((s for s in sections if s["start"] <= value < s["end"]), None)
    if not symbols:
        symbol = None
    else:
        addresses = [item["address"] for item in symbols]
        index = bisect.bisect_right(addresses, value) - 1
        symbol = symbols[index] if index >= 0 else None
    return {
        "address": address,
        "section": (section["segment"] + "," + section["section"]) if section else None,
        "executable_segment": section["executable_segment"] if section else None,
        "nearest_symbol": symbol["name"] if symbol else None,
        "nearest_symbol_address": hex(symbol["address"]) if symbol else None,
        "offset_from_nearest_symbol": value - symbol["address"] if symbol else None,
    }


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
    for line in output.splitlines():
        header = HEADER_RE.match(line.strip())
        if header:
            target, kind, start, size = header.groups()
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
        columns = assembly.split("\\t")
        if len(columns) >= 2:
            assembly = " ".join(columns[-2:])
        call = CALL_RE.search(assembly)
        if not call:
            continue
        mnemonic, operand = call.groups()
        mnemonic = mnemonic.lower()
        current[mnemonic + "_count"] += 1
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
    sections, symbols = parse_macho_symbols(image.read_bytes())
    for record in records:
        record["direct_call_edges"] = [resolve_call_target(target, sections, symbols) for target in record["direct_call_targets"]]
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
                report["images"].append({
                    "image": label,
                    "requested_target_count": len(targets_by_image.get(label, [])),
                    "function_or_window_count": sum(r["resolution"] != "unresolved" for r in records),
                    "initializer_targets": records,
                })

    for item in report["images"]:
        resolved = item["function_or_window_count"]
        total = item["requested_target_count"]
        direct = sum(len(row["direct_call_targets"]) for row in item["initializer_targets"])
        indirect = sum(row["blr_count"] + row["br_count"] for row in item["initializer_targets"])
        print(f'[{item["image"]}] targets={total} disassembled={resolved} direct_calls={direct} indirect_branches={indirect}')
    write_json_report(report, args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
