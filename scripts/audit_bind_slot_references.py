#!/usr/bin/env python3
"""Map chained dyld bind slots back to ADRP/ADD/LDR instruction references.

This conservative scan recognizes common PC-relative address materialization
patterns and reports exact matches to known dyld bind-slot addresses. It is not
a complete ARM64 data-flow engine or runtime reachability proof.
"""
from __future__ import annotations

import argparse
import bisect
import json
import re
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

try:
    from .audit_legacy_import_strength import IMAGES, audit_ipa
except ImportError:
    from audit_legacy_import_strength import IMAGES, audit_ipa

INSN_RE = re.compile(r"^\s*([0-9a-fA-F]{6,16}):\s*(.*?)\s*$")
LABEL_RE = re.compile(r"^([0-9a-fA-F]{6,16}) <(.+)>:$")
ADRP_RE = re.compile(r"^adrp\s+(x\d+),\s*#?(-?(?:0x[0-9a-fA-F]+|[0-9]+))(?:\s*;\s*(0x[0-9a-fA-F]+))?(?:\s+<[^>]+>)?$", re.I)
ADR_RE = re.compile(r"^adr\s+(x\d+),\s*#?(0x[0-9a-fA-F]+|[0-9]+)(?:\s+<[^>]+>)?$", re.I)
ADD_RE = re.compile(r"^add\s+(x\d+),\s*(x\d+),\s*#?(0x[0-9a-fA-F]+|[0-9]+)(?:\s+<[^>]+>)?$", re.I)
SUB_RE = re.compile(r"^sub\s+(x\d+),\s*(x\d+),\s*#?(0x[0-9a-fA-F]+|[0-9]+)(?:\s+<[^>]+>)?$", re.I)
LDUR_RE = re.compile(r"^ldur\s+(x\d+),\s*\[\s*(x\d+),\s*#?(-?(?:0x[0-9a-fA-F]+|[0-9]+))\s*\](?:\s+<[^>]+>)?$", re.I)
LDP_RE = re.compile(r"^(ldp|ldnp)\s+(x\d+),\s*(x\d+),\s*\[\s*(x\d+)(?:\s*,\s*#?(-?(?:0x[0-9a-fA-F]+|[0-9]+)))?\s*\](?:\s+<[^>]+>)?$", re.I)
LDR_RE = re.compile(r"^ldr\s+(x\d+),\s*\[\s*(x\d+)(?:\s*,\s*#?(0x[0-9a-fA-F]+|[0-9]+))?\s*\](?:\s+<[^>]+>)?$", re.I)
MOVZ_RE = re.compile(r"^movz\s+(x\d+),\s*#?(0x[0-9a-fA-F]+|[0-9]+)(?:\s*,\s*lsl\s*#(0|16|32|48))?$", re.I)
MOVK_RE = re.compile(r"^movk\s+(x\d+),\s*#?(0x[0-9a-fA-F]+|[0-9]+)(?:\s*,\s*lsl\s*#(0|16|32|48))?$", re.I)
MOV_IMM_RE = re.compile(r"^mov\s+(x\d+),\s*#?(0x[0-9a-fA-F]+|[0-9]+)$", re.I)
ADD_REG_RE = re.compile(r"^add\s+(x\d+),\s*(x\d+),\s*(x\d+)(?:,\s*lsl\s*#(0|1|2|3|4))?$", re.I)
LDR_REG_RE = re.compile(r"^ldr\s+(x\d+),\s*\[\s*(x\d+)\s*,\s*(x\d+)(?:,\s*lsl\s*#(0|1|2|3|4))?\s*\](?:\s+<[^>]+>)?$", re.I)
MOV_RE = re.compile(r"^mov\s+(x\d+),\s*(x\d+)$", re.I)
COPY_ALIAS_RE = re.compile(r"^(?:orr\s+(x\d+),\s*xzr,\s*(x\d+)|add\s+(x\d+),\s*(x\d+),\s*#?(?:0x0+|0+)|lsl\s+(x\d+),\s*(x\d+),\s*#?(?:0x0+|0+))$", re.I)
INDIRECT_BRANCH_RE = re.compile(r"^(blr|br)\s+(x\d+)$", re.I)
DIRECT_CALL_RE = re.compile(r"^bl\s+(0x[0-9a-fA-F]+)(?:\s+<[^>]+>)?$", re.I)


def split_assembly(line: str) -> str:
    # llvm-objdump separates mnemonic and operands with tabs; taking the last
    # tab-delimited field drops the mnemonic and makes every pattern miss.
    return re.sub(r"\s+", " ", line.replace("\t", " ")).strip().lower()


def parse_int(value: str | None) -> int:
    return 0 if value is None else int(value, 0)


def parse_function_starts(raw: bytes) -> list[int]:
    """Decode LC_FUNCTION_STARTS into sorted __TEXT VM addresses."""
    if len(raw) < 32:
        raise ValueError("file is too small for a Mach-O header")
    magic, cpu_type, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from("<IiiIIIII", raw, 0)
    if magic != 0xFEEDFACF or cpu_type != 0x0100000C:
        raise ValueError("only thin little-endian arm64 Mach-O images are supported")
    cursor, command_end = 32, 32 + sizeofcmds
    text_vmaddr = None
    function_data = None
    for _ in range(ncmds):
        command, command_size = struct.unpack_from("<II", raw, cursor)
        if command_size < 8 or cursor + command_size > command_end:
            raise ValueError("malformed Mach-O load command")
        if command == 0x19:  # LC_SEGMENT_64
            segname = raw[cursor + 8:cursor + 24].split(b"\0", 1)[0]
            if segname == b"__TEXT":
                text_vmaddr = struct.unpack_from("<Q", raw, cursor + 24)[0]
        elif command == 0x26:  # LC_FUNCTION_STARTS
            dataoff, datasize = struct.unpack_from("<II", raw, cursor + 8)
            function_data = raw[dataoff:dataoff + datasize]
        cursor += command_size
    if text_vmaddr is None or function_data is None:
        return []
    if dataoff + datasize > len(raw):
        raise ValueError("LC_FUNCTION_STARTS data extends beyond Mach-O image")
    starts, offset, address = [], 0, text_vmaddr
    while offset < len(function_data):
        value = 0
        shift = 0
        while offset < len(function_data):
            byte = function_data[offset]
            offset += 1
            value |= (byte & 0x7f) << shift
            if not byte & 0x80:
                break
            shift += 7
        if value == 0:
            break
        address += value
        starts.append(address)
    return starts


def parse_symbol_names(raw: bytes) -> dict[int, str]:
    """Read defined section symbols from LC_SYMTAB, keyed by exact VM address."""
    if len(raw) < 32:
        raise ValueError("file is too small for a Mach-O header")
    magic, cpu_type, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from("<IiiIIIII", raw, 0)
    if magic != 0xFEEDFACF or cpu_type != 0x0100000C:
        raise ValueError("only thin little-endian arm64 Mach-O images are supported")
    cursor, command_end = 32, 32 + sizeofcmds
    symtab = None
    for _ in range(ncmds):
        command, command_size = struct.unpack_from("<II", raw, cursor)
        if command_size < 8 or cursor + command_size > command_end:
            raise ValueError("malformed Mach-O load command")
        if command == 0x2:  # LC_SYMTAB
            symoff, nsyms, stroff, strsize = struct.unpack_from("<IIII", raw, cursor + 8)
            symtab = (symoff, nsyms, stroff, strsize)
        cursor += command_size
    if symtab is None:
        return {}
    symoff, nsyms, stroff, strsize = symtab
    if symoff + nsyms * 16 > len(raw) or stroff + strsize > len(raw):
        raise ValueError("LC_SYMTAB data extends beyond Mach-O image")
    strings = raw[stroff:stroff + strsize]
    names = {}
    for index in range(nsyms):
        strx, n_type, _, _, value = struct.unpack_from("<IBBHQ", raw, symoff + index * 16)
        # Keep defined section symbols only; omit STAB/debug and undefined imports.
        if value == 0 or (n_type & 0x0e) != 0x0e or strx == 0 or strx >= len(strings):
            continue
        end = strings.find(bytes([0]), strx)
        if end < 0:
            continue
        name = strings[strx:end].decode("utf-8", errors="replace")
        if name:
            names.setdefault(value, name)
    return names


def parse_instruction_references(lines, slot_metadata: dict[int, list[dict]], function_starts=None, direct_call_functions=None, symbol_names=None) -> dict:
    hits = []
    registers: dict[str, int] = {}
    loaded_bindings: dict[str, int] = {}
    indirect_calls = []
    direct_calls = []
    current_function = None
    active_function_start = None
    instruction_count = 0
    mnemonic_counts: dict[str, int] = {}
    adrp_samples: list[str] = []
    function_starts = sorted(function_starts or [])
    symbol_names = symbol_names or {}
    for raw_line in lines:
        label = LABEL_RE.match(raw_line.strip())
        if label:
            current_function = label.group(2)
            registers.clear()
            loaded_bindings.clear()
            continue
        match = INSN_RE.match(raw_line)
        if not match:
            continue
        address = int(match.group(1), 16)
        if function_starts:
            index = bisect.bisect_right(function_starts, address) - 1
            next_function_start = function_starts[index] if index >= 0 else None
            if next_function_start != active_function_start:
                # Disassembly may omit local-function labels. LC_FUNCTION_STARTS
                # is authoritative for boundaries: never carry register or
                # loaded-bind provenance from one function into the next.
                registers.clear()
                loaded_bindings.clear()
                active_function_start = next_function_start
            current_function = hex(next_function_start) if next_function_start is not None else None
        assembly = split_assembly(match.group(2)).split(" // ", 1)[0].strip()
        if not assembly:
            continue
        instruction_count += 1
        mnemonic = assembly.split(None, 1)[0].lower()
        mnemonic_counts[mnemonic] = mnemonic_counts.get(mnemonic, 0) + 1
        if mnemonic == "adrp" and len(adrp_samples) < 20:
            adrp_samples.append(assembly)

        adr = ADR_RE.match(assembly)
        if adr:
            dest, target = adr.groups()
            registers[dest] = parse_int(target)
            loaded_bindings.pop(dest, None)
            continue
        adrp = ADRP_RE.match(assembly)
        if adrp:
            # LLVM may print ADRP as a signed page delta followed by
            # "; 0xABSOLUTE_PAGE". Prefer the resolved absolute address.
            page_address = adrp.group(3) or adrp.group(2)
            registers[adrp.group(1)] = parse_int(page_address) & ~0xFFF
            loaded_bindings.pop(adrp.group(1), None)
            continue
        movz = MOVZ_RE.match(assembly)
        if movz:
            dest, immediate, shift = movz.groups()
            registers[dest] = parse_int(immediate) << int(shift or 0)
            loaded_bindings.pop(dest, None)
            continue
        movk = MOVK_RE.match(assembly)
        if movk:
            dest, immediate, shift = movk.groups()
            if dest in registers:
                bit_shift = int(shift or 0)
                mask = 0xFFFF << bit_shift
                registers[dest] = (registers[dest] & ~mask) | ((parse_int(immediate) & 0xFFFF) << bit_shift)
            else:
                registers.pop(dest, None)
            loaded_bindings.pop(dest, None)
            continue
        mov_imm = MOV_IMM_RE.match(assembly)
        if mov_imm:
            dest, immediate = mov_imm.groups()
            registers[dest] = parse_int(immediate)
            loaded_bindings.pop(dest, None)
            continue
        copy_alias = COPY_ALIAS_RE.match(assembly)
        if copy_alias:
            groups = copy_alias.groups()
            dest, source = next((groups[i], groups[i + 1]) for i in (0, 2, 4) if groups[i])
            if source in registers:
                registers[dest] = registers[source]
            else:
                registers.pop(dest, None)
            if source in loaded_bindings:
                loaded_bindings[dest] = loaded_bindings[source]
            else:
                loaded_bindings.pop(dest, None)
            continue
        add_reg = ADD_REG_RE.match(assembly)
        if add_reg:
            dest, left, right, shift = add_reg.groups()
            if left in registers and right in registers:
                registers[dest] = registers[left] + (registers[right] << int(shift or 0))
            else:
                registers.pop(dest, None)
            loaded_bindings.pop(dest, None)
            continue
        add = ADD_RE.match(assembly)
        if add:
            dest, source, immediate = add.groups()
            if source in registers:
                registers[dest] = registers[source] + parse_int(immediate)
            else:
                registers.pop(dest, None)
            loaded_bindings.pop(dest, None)
            continue
        sub = SUB_RE.match(assembly)
        if sub:
            dest, source, immediate = sub.groups()
            if source in registers:
                registers[dest] = registers[source] - parse_int(immediate)
            else:
                registers.pop(dest, None)
            loaded_bindings.pop(dest, None)
            continue
        pair_load = LDP_RE.match(assembly)
        if pair_load:
            _, dest1, dest2, base, displacement = pair_load.groups()
            base_address = registers.get(base)
            for dest, offset in ((dest1, 0), (dest2, 8)):
                loaded_bindings.pop(dest, None)
                registers.pop(dest, None)
                if base_address is not None:
                    slot = base_address + parse_int(displacement) + offset
                    if slot in slot_metadata:
                        loaded_bindings[dest] = slot
                        for meta in slot_metadata[slot]:
                            hits.append({
                                "instruction_address": hex(address),
                                "instruction": assembly,
                                "function": current_function,
                                "bind_slot_vm_address": hex(slot),
                                "pair_register": dest,
                                **meta,
                            })
            continue

        ldr_reg = LDR_REG_RE.match(assembly)
        if ldr_reg:
            dest, base, index, shift = ldr_reg.groups()
            loaded_bindings.pop(dest, None)
            if base in registers and index in registers:
                slot = registers[base] + (registers[index] << int(shift or 0))
                if slot in slot_metadata:
                    loaded_bindings[dest] = slot
                    for meta in slot_metadata[slot]:
                        hits.append({
                            "instruction_address": hex(address),
                            "instruction": assembly,
                            "function": current_function,
                            "bind_slot_vm_address": hex(slot),
                            "addressing": "register-offset",
                            **meta,
                        })
            registers.pop(dest, None)
            continue

        ldr = LDR_RE.match(assembly) or LDUR_RE.match(assembly)
        if ldr:
            dest, base, displacement = ldr.groups()
            loaded_bindings.pop(dest, None)
            if base in registers:
                slot = registers[base] + parse_int(displacement)
                if slot in slot_metadata:
                    loaded_bindings[dest] = slot
                    for meta in slot_metadata[slot]:
                        hits.append({
                            "instruction_address": hex(address),
                            "instruction": assembly,
                            "function": current_function,
                            "bind_slot_vm_address": hex(slot),
                            **meta,
                        })
            else:
                loaded_bindings.pop(dest, None)
            registers.pop(dest, None)
            continue
        mov = MOV_RE.match(assembly)
        if mov:
            dest, source = mov.groups()
            if source in registers:
                registers[dest] = registers[source]
            else:
                registers.pop(dest, None)
            if source in loaded_bindings:
                loaded_bindings[dest] = loaded_bindings[source]
            else:
                loaded_bindings.pop(dest, None)
            continue
        branch = INDIRECT_BRANCH_RE.match(assembly)
        if branch:
            kind, register = branch.groups()
            if register in loaded_bindings:
                slot = loaded_bindings[register]
                for meta in slot_metadata.get(slot, []):
                    indirect_calls.append({
                        "branch_kind": kind.lower(),
                        "instruction_address": hex(address),
                        "instruction": assembly,
                        "function": current_function,
                        "bind_slot_vm_address": hex(slot),
                        **meta,
                    })
            # BLR returns to this function and, like BL, may clobber x0-x18
            # and x30. Do not carry stale bind pointers across the call.
            if kind.lower() == "blr":
                for reg in [*(f"x{i}" for i in range(19)), "x30"]:
                    registers.pop(reg, None)
                    loaded_bindings.pop(reg, None)
            continue
        direct = DIRECT_CALL_RE.match(assembly)
        if direct:
            target_address = parse_int(direct.group(1))
            if function_starts:
                target_index = bisect.bisect_right(function_starts, target_address) - 1
                target_start = function_starts[target_index] if target_index >= 0 else None
                target_function = hex(target_start) if target_start is not None else None
                target_is_function_start = target_start == target_address
                target_offset = target_address - target_start if target_start is not None else None
            else:
                target_function = None
                target_is_function_start = False
                target_offset = None
            if direct_call_functions is None or current_function in direct_call_functions or target_function in direct_call_functions:
                direct_calls.append({
                    "instruction_address": hex(address),
                    "instruction": assembly,
                    "caller_function": current_function,
                    "target_address": hex(target_address),
                    "target_function": target_function,
                    "target_is_function_start": target_is_function_start,
                    "target_offset_from_function_start": target_offset,
                    "caller_symbol": symbol_names.get(function_starts[bisect.bisect_right(function_starts, address) - 1]) if function_starts and bisect.bisect_right(function_starts, address) > 0 else None,
                    "target_symbol": symbol_names.get(target_address),
                })
            # A direct function call has the same AAPCS64 caller-saved
            # clobbers; stale register values must not create false BLR hits.
            for reg in [*(f"x{i}" for i in range(19)), "x30"]:
                registers.pop(reg, None)
                loaded_bindings.pop(reg, None)
            continue

        # Any other instruction with an X-register destination kills its value.
        first = re.match(r"^[a-z0-9.]+\s+(x\d+)\b", assembly)
        if first:
            registers.pop(first.group(1), None)
            loaded_bindings.pop(first.group(1), None)

    # A bind slot can be surfaced more than once by chained-fixup metadata.
    # Collapse identical semantic branch observations before reporting counts.
    unique_indirect_calls = []
    seen_indirect_calls = set()
    for call in indirect_calls:
        key = tuple(sorted(call.items()))
        if key not in seen_indirect_calls:
            seen_indirect_calls.add(key)
            unique_indirect_calls.append(call)
    indirect_calls = unique_indirect_calls

    referenced = {int(hit["bind_slot_vm_address"], 16) for hit in hits}
    return {
        "instruction_count": instruction_count,
        "mnemonic_counts": mnemonic_counts,
        "adrp_samples": adrp_samples,
        "reference_count": len(hits),
        "referenced_slot_count": len(referenced),
        "unreferenced_bind_slot_count": len(set(slot_metadata) - referenced),
        "hits": hits,
        "indirect_call_count": len(indirect_calls),
        "indirect_calls": indirect_calls,
        "direct_call_count": len(direct_calls),
        "direct_calls": direct_calls,
    }


def build_slot_metadata(image_report: dict) -> dict[int, list[dict]]:
    slots: dict[int, list[dict]] = {}
    for framework, details in image_report.get("targets", {}).items():
        for symbol, binding in details.get("symbol_bind_sites", {}).items():
            for address in binding.get("vm_addresses", []):
                slot = int(address, 0)
                metadata = {
                    "framework": framework,
                    "symbol": symbol,
                    "weak_import": bool(binding.get("weak_import")),
                }
                # A symbol may expose the same chained bind address more than
                # once in the inventory. Keep one semantic record per slot so
                # downstream instruction and indirect-call counts are unique.
                bucket = slots.setdefault(slot, [])
                if metadata not in bucket:
                    bucket.append(metadata)
    return slots


def scan_image(objdump: str, image: Path, slots: dict[int, list[dict]]) -> dict:
    if not slots:
        return {"instruction_count": 0, "mnemonic_counts": {}, "adrp_samples": [], "reference_count": 0,
                "referenced_slot_count": 0, "unreferenced_bind_slot_count": 0,
                "hits": [], "indirect_call_count": 0, "indirect_calls": [], "direct_call_count": 0, "direct_calls": []}
    command = [objdump, "--macho", "--disassemble", "--no-show-raw-insn",
               "--print-imm-hex", "--section=__text", str(image)]
    process = subprocess.Popen(command, text=True, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, errors="replace")
    assert process.stdout is not None
    raw_image = image.read_bytes()
    function_starts = parse_function_starts(raw_image)
    symbol_names = parse_symbol_names(raw_image)
    result = parse_instruction_references(process.stdout, slots, function_starts, direct_call_functions=set(), symbol_names=symbol_names)
    returncode = process.wait()
    if returncode:
        raise RuntimeError(f"llvm-objdump failed ({returncode})")
    # All target images are arm64 and contain substantial code. A zero-ADRP
    # result at this scale almost certainly means the disassembly parser broke;
    # fail closed rather than publishing a misleading all-unreferenced report.
    if result["instruction_count"] > 1000 and not result["mnemonic_counts"].get("adrp"):
        raise RuntimeError("parsed disassembly contains no ADRP instructions; refusing a false zero-reference report")
    # Second pass keeps only edges entering/leaving functions that reference
    # missing-framework bind slots, avoiding millions of unrelated BL records.
    relevant_functions = {hit["function"] for hit in result["hits"] if hit.get("function")}
    if relevant_functions:
        edge_process = subprocess.Popen(command, text=True, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, errors="replace")
        assert edge_process.stdout is not None
        edge_scan = parse_instruction_references(edge_process.stdout, {}, function_starts,
                                                 direct_call_functions=relevant_functions,
                                                 symbol_names=symbol_names)
        if edge_process.wait():
            raise RuntimeError("llvm-objdump direct-call pass failed")
        result["direct_calls"] = edge_scan["direct_calls"]
        result["direct_call_count"] = edge_scan["direct_call_count"]
    return result


def audit_ipa_bind_references(ipa: Path, objdump: str) -> dict:
    import_report = audit_ipa(ipa)
    report = {
        "scope": "Exact ADRP/ADD/LDR references to chained dyld bind slots in __text; not full ARM64 data-flow or runtime reachability proof.",
        "ipa": ipa.name,
        "images": [],
    }
    with tempfile.TemporaryDirectory(prefix="bind-slot-scan-") as temp:
        with zipfile.ZipFile(ipa) as archive:
            names = set(archive.namelist())
            for label, member in IMAGES.items():
                image_report = import_report["images"].get(label, {})
                slots = build_slot_metadata(image_report)
                if member not in names:
                    raise RuntimeError(f"required Mach-O image missing: {member}")
                image = Path(temp) / label.replace("/", "_")
                image.write_bytes(archive.read(member))
                scan = scan_image(objdump, image, slots)
                report["images"].append({
                    "image": label,
                    "target_bind_slot_count": len(slots),
                    **scan,
                })
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", type=Path)
    parser.add_argument("--objdump", required=True)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    report = audit_ipa_bind_references(args.ipa, args.objdump)
    args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for image in report["images"]:
        print(f'[{image["image"]}] slots={image["target_bind_slot_count"]} '
              f'references={image["reference_count"]} '
              f'referenced_slots={image["referenced_slot_count"]} '
              f'unreferenced_slots={image["unreferenced_bind_slot_count"]}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
