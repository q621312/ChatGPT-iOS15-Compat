#!/usr/bin/env python3
"""Trace direct and indirect call instructions in resolved Mach-O initializers.

This is a static call-site inventory only. Direct BL targets may be linker
stubs; BLR targets are runtime-indirect. Neither category proves execution.
"""
from __future__ import annotations

import argparse
import bisect
import json
import re
import subprocess
import struct
import tempfile
import zipfile
from pathlib import Path

try:
    from .audit_initializer_targets import TARGETS, audit_image
    from .disassemble_macho_functions import parse_macho, function_starts, make_slice, run
except ImportError:
    from audit_initializer_targets import TARGETS, audit_image
    from disassemble_macho_functions import parse_macho, function_starts, make_slice, run

CALL_RE = re.compile(r"^\s*([0-9a-fA-F]+):.*?\b(bl|blr)\s+(.+?)\s*$")


def parse_call_sites(disassembly: str) -> dict:
    direct, indirect, recent_instructions = [], [], []
    instruction_re = re.compile(r"^\s*([0-9a-fA-F]+):\s+(?:[0-9a-fA-F]{8}\s+)?(.+?)\s*$")
    for line in disassembly.splitlines():
        match = CALL_RE.match(line)
        if match:
            address, opcode, operand = match.groups()
            site = {"instruction": hex(int(address, 16)), "operand": operand.strip()}
            if opcode == "bl":
                target = re.match(r"(?:0x)?([0-9a-fA-F]+)\b", operand.strip())
                if target:
                    site["target"] = hex(int(target.group(1), 16))
                direct.append(site)
            else:
                # Context is retained for manual/backward-slice analysis, not treated as a resolved target.
                site["context_before"] = list(recent_instructions[-24:])
                indirect.append(site)
        decoded = instruction_re.match(line)
        if decoded:
            address_text, assembly = decoded.groups()
            recent_instructions.append({"address": hex(int(address_text, 16)),
                                        "assembly": assembly.strip()})
            recent_instructions = recent_instructions[-24:]
    return {"direct_bl_count": len(direct), "direct_bl": direct,
            "indirect_blr_count": len(indirect), "indirect_blr": indirect}


def classify_indirect_call_origins(calls: list[dict]) -> list[dict]:
    """Classify the nearest visible definition of each BLR target register.

    Bounded local heuristic only: it does not follow stack stores, object
    construction, control-flow joins, or values across basic blocks.
    """
    classified = []
    for call in calls:
        row = dict(call)
        register = row.get("operand", "").strip().lower()
        if not re.fullmatch(r"x(?:[0-9]|1[0-9]|2[0-9]|30)", register):
            row["target_origin_classification"] = "unsupported_target_operand"
            classified.append(row)
            continue
        context = row.get("context_before", [])
        definitions = []
        for instruction in context:
            assembly = " ".join(instruction.get("assembly", "").split("\t")[-2:]).strip().lower()
            parts = assembly.split(None, 1)
            if len(parts) == 2 and parts[1].split(",", 1)[0].strip() == register:
                definitions.append({"address": instruction["address"], "assembly": instruction["assembly"]})
        row["target_register_definitions"] = definitions
        origin = None
        for instruction in reversed(context):
            assembly = " ".join(instruction.get("assembly", "").split("\t")[-2:]).strip().lower()
            parts = assembly.split(None, 1)
            if len(parts) != 2:
                continue
            opcode, operands = parts
            if operands.split(",", 1)[0].strip() != register:
                continue
            origin = instruction
            if opcode.startswith(("ldr", "ldur")):
                memory = re.search(r"\[\s*(x(?:[0-9]|1[0-9]|2[0-9]|30)|sp)(?:\s*,\s*#?([^\]]+))?\s*\]", operands)
                if memory:
                    base, offset = memory.groups()
                    row["target_origin_classification"] = (
                        "stack_slot_load" if base == "sp" else "object_or_global_memory_load"
                    )
                    row["target_origin_base_register"] = base
                    if offset:
                        row["target_origin_offset"] = offset.strip()
                else:
                    row["target_origin_classification"] = "memory_load_unparsed"
            elif opcode in ("mov", "orr"):
                row["target_origin_classification"] = "register_copy_or_alias"
            elif opcode in ("adr", "adrp"):
                row["target_origin_classification"] = "pc_relative_address_materialization"
            elif opcode.startswith(("movz", "movk")):
                row["target_origin_classification"] = "immediate_materialization"
            else:
                row["target_origin_classification"] = "other_register_definition"
            break
        if origin is None:
            row["target_origin_classification"] = "no_definition_in_bounded_context"
        else:
            row["target_origin_instruction"] = origin["address"]
            row["target_origin_assembly"] = origin["assembly"]
        classified.append(row)
    return classified


def summarize_image_traces(image_report: dict) -> dict:
    """Return deterministic coverage and call-site totals for one image."""
    traces = image_report.get("traces", [])
    completed = [row for row in traces if row.get("status") == "disassembled"]
    return {
        "initializer_count": image_report.get("initializer_count", len(traces)),
        "disassembled_initializer_count": len(completed),
        "unresolved_initializer_count": len(traces) - len(completed),
        "direct_bl_count": sum(row.get("direct_bl_count", 0) for row in completed),
        "indirect_blr_count": sum(row.get("indirect_blr_count", 0) for row in completed),
    }


def summarize_report(images: list[dict]) -> dict:
    """Aggregate per-image summaries without losing the detailed traces."""
    summaries = {row["image"]: summarize_image_traces(row) for row in images}
    totals = {
        key: sum(item[key] for item in summaries.values())
        for key in ("initializer_count", "disassembled_initializer_count",
                    "unresolved_initializer_count", "direct_bl_count",
                    "indirect_blr_count")
    }
    return {"summary": {"images": summaries, "totals": totals}}


def parse_symbol_names(raw: bytes) -> dict[int, str]:
    """Read defined arm64 nlist symbols, keyed by their exact VM address."""
    if len(raw) < 32:
        raise ValueError("file is too small for a Mach-O header")
    magic, cpu_type, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from("<IiiIIIII", raw, 0)
    if magic != 0xFEEDFACF or cpu_type != 0x0100000C:
        raise ValueError("only thin little-endian arm64 Mach-O images are supported")
    command_end = 32 + sizeofcmds
    if command_end > len(raw):
        raise ValueError("load-command region extends beyond file")
    symtab = None
    cursor = 32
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
        # N_STAB entries and undefined/non-section symbols are not code labels.
        if (n_type & 0xE0) or (n_type & 0x0E) != 0x0E or value == 0 or strx == 0 or strx >= len(strings):
            continue
        end = strings.find(bytes([0]), strx)
        if end < 0:
            continue
        name = strings[strx:end].decode("utf-8", errors="replace")
        if name:
            names.setdefault(value, name)
    return names


def parse_macho_sections(raw: bytes) -> list[dict]:
    """Return section address ranges and symbol-stub indexing metadata."""
    if len(raw) < 32:
        raise ValueError("file is too small for a Mach-O header")
    magic, cpu_type, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from("<IiiIIIII", raw, 0)
    if magic != 0xFEEDFACF or cpu_type != 0x0100000C:
        raise ValueError("only thin little-endian arm64 Mach-O images are supported")
    command_end = 32 + sizeofcmds
    if command_end > len(raw):
        raise ValueError("load-command region extends beyond file")
    sections = []
    cursor = 32
    for _ in range(ncmds):
        command, command_size = struct.unpack_from("<II", raw, cursor)
        if command_size < 8 or cursor + command_size > command_end:
            raise ValueError("malformed Mach-O load command")
        if command == 0x19 and command_size >= 72:  # LC_SEGMENT_64
            segment_name = raw[cursor + 8:cursor + 24].split(bytes([0]), 1)[0].decode("ascii", "replace")
            nsects = struct.unpack_from("<I", raw, cursor + 64)[0]
            section_cursor = cursor + 72
            if section_cursor + nsects * 80 > cursor + command_size:
                raise ValueError("section table exceeds LC_SEGMENT_64")
            for _section in range(nsects):
                values = struct.unpack_from("<16s16sQQIIIIIIII", raw, section_cursor)
                sectname = values[0].split(bytes([0]), 1)[0].decode("ascii", "replace")
                segname = values[1].split(bytes([0]), 1)[0].decode("ascii", "replace")
                addr, size, offset, align, reloff, nreloc, flags, reserved1, reserved2, reserved3 = values[2:]
                sections.append({"segment": segname or segment_name, "name": sectname,
                                 "address": addr, "size": size, "flags": flags,
                                 "reserved1": reserved1, "reserved2": reserved2})
                section_cursor += 80
        cursor += command_size
    return sections

def parse_stub_symbol_map(raw: bytes, sections: list[dict]) -> dict[int, str]:
    """Resolve S_SYMBOL_STUBS entries through LC_DYSYMTAB indirect symbols."""
    symtab = None
    indirect_table = None
    _, _, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from("<IiiIIIII", raw, 0)
    command_end = 32 + sizeofcmds
    cursor = 32
    for _ in range(ncmds):
        command, command_size = struct.unpack_from("<II", raw, cursor)
        if command == 0x2 and command_size >= 24:
            symoff, nsyms, stroff, strsize = struct.unpack_from("<IIII", raw, cursor + 8)
            symtab = (symoff, nsyms, stroff, strsize)
        elif command == 0xB and command_size >= 80:  # LC_DYSYMTAB
            indirectsymoff, nindirectsyms = struct.unpack_from("<II", raw, cursor + 56)
            indirect_table = (indirectsymoff, nindirectsyms)
        cursor += command_size
    if symtab is None or indirect_table is None:
        return {}
    symoff, nsyms, stroff, strsize = symtab
    indirectsymoff, nindirectsyms = indirect_table
    if symoff + nsyms * 16 > len(raw) or stroff + strsize > len(raw) or indirectsymoff + nindirectsyms * 4 > len(raw):
        raise ValueError("symbol or indirect-symbol table extends beyond Mach-O image")
    strings = raw[stroff:stroff + strsize]
    result = {}
    for section in sections:
        if (section["flags"] & 0xFF) != 0x8 or not section["reserved2"]:
            continue
        count = section["size"] // section["reserved2"]
        for stub_index in range(count):
            indirect_index = section["reserved1"] + stub_index
            if indirect_index >= nindirectsyms:
                continue
            symbol_index = struct.unpack_from("<I", raw, indirectsymoff + indirect_index * 4)[0]
            if symbol_index & 0xC0000000 or symbol_index >= nsyms:
                continue
            strx = struct.unpack_from("<I", raw, symoff + symbol_index * 16)[0]
            if strx == 0 or strx >= len(strings):
                continue
            end = strings.find(bytes([0]), strx)
            if end < 0:
                continue
            name = strings[strx:end].decode("utf-8", errors="replace")
            if name:
                result[section["address"] + stub_index * section["reserved2"]] = name
    return result

def classify_direct_call_targets(calls: list[dict], starts: list[int], symbols: dict[int, str], sections: list[dict] | None = None, stub_symbols: dict[int, str] | None = None) -> list[dict]:
    """Attach exact/containing function symbol evidence without guessing indirect BLR targets."""
    ordered = sorted(starts)
    sections = sections or []
    stub_symbols = stub_symbols or {}
    classified = []
    for call in calls:
        row = dict(call)
        target_text = row.get("target")
        if target_text is None:
            row["target_classification"] = "unresolved_operand"
            classified.append(row)
            continue
        target = int(target_text, 16)
        row["target_symbol"] = symbols.get(target)
        section = next((item for item in sections if item["address"] <= target < item["address"] + item["size"]), None)
        if section is not None:
            row["target_section"] = section["segment"] + "," + section["name"]
            row["target_section_offset"] = target - section["address"]
            if (section["flags"] & 0xFF) == 0x8 and section["reserved2"]:
                row["stub_index"] = section["reserved1"] + ((target - section["address"]) // section["reserved2"])
                row["stub_size"] = section["reserved2"]
                row["stub_symbol"] = stub_symbols.get(section["address"] + ((target - section["address"]) // section["reserved2"]) * section["reserved2"])
                row["target_classification"] = "symbol_stub_section"
                classified.append(row)
                continue
        index = bisect.bisect_right(ordered, target) - 1
        if index < 0:
            row["target_classification"] = "no_containing_function"
        else:
            start = ordered[index]
            end = ordered[index + 1] if index + 1 < len(ordered) else start + 4
            if not start <= target < end:
                row["target_classification"] = "outside_function_bounds"
            else:
                row["target_function_start"] = hex(start)
                row["target_function_symbol"] = symbols.get(start)
                row["target_offset"] = target - start
                if target in symbols:
                    row["target_classification"] = "exact_symbol"
                elif target == start:
                    row["target_classification"] = "function_start"
                else:
                    row["target_classification"] = "containing_function_only"
        classified.append(row)
    return classified


def trace_image(label: str, image: Path, objdump: str) -> dict:
    init_report = audit_image(label, image)
    raw, segments = parse_macho(image)
    starts = function_starts(objdump, image)
    symbols = parse_symbol_names(raw)
    sections = parse_macho_sections(raw)
    stub_symbols = parse_stub_symbol_map(raw, sections)
    traces = []
    with tempfile.TemporaryDirectory(prefix="initializer-calls-") as temp:
        for row in init_report["initializers"]:
            if row.get("status") != "resolved-text":
                continue
            target = int(row["target"], 16)
            index = bisect.bisect_right(starts, target) - 1
            if index < 0:
                traces.append({"initializer": row["slot"], "target": row["target"],
                               "status": "no_function_start"})
                continue
            start = starts[index]
            end = starts[index + 1] if index + 1 < len(starts) else start + 4
            if not start <= target < end or end - start > 8192:
                traces.append({"initializer": row["slot"], "target": row["target"],
                               "function": hex(start), "status": "function_boundary_or_size_unresolved"})
                continue
            sliced = Path(temp) / f"{start:x}.macho"
            try:
                make_slice(raw, segments, start, end - start, sliced)
                text = run([objdump, "--macho", "--disassemble", str(sliced)], 30)
                calls = parse_call_sites(text)
                calls["direct_bl"] = classify_direct_call_targets(calls["direct_bl"], starts, symbols, sections, stub_symbols)
                calls["indirect_blr"] = classify_indirect_call_origins(calls["indirect_blr"])
                traces.append({"initializer": row["slot"], "target": row["target"],
                               "initializer_symbol": symbols.get(target),
                               "function": hex(start), "function_symbol": symbols.get(start),
                               "function_size": end - start,
                               "status": "disassembled", **calls})
            except RuntimeError as exc:
                traces.append({"initializer": row["slot"], "target": row["target"],
                               "function": hex(start), "status": "disassembly_failed",
                               "error": str(exc)[:500]})
    return {"image": label, "initializer_count": len(init_report["initializers"]),
            "traces": traces}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ipa", required=True, type=Path)
    parser.add_argument("--objdump", default="/usr/bin/llvm-objdump")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    results = []
    with tempfile.TemporaryDirectory(prefix="initializer-call-audit-") as temp:
        with zipfile.ZipFile(args.ipa) as archive:
            members = set(archive.namelist())
            for label, member in TARGETS.items():
                if member not in members:
                    raise SystemExit(f"required Mach-O image missing: {member}")
                image = Path(temp) / label
                image.write_bytes(archive.read(member))
                results.append(trace_image(label, image, args.objdump))
    report = {"scope": "initializer function call-site inventory; not runtime reachability proof",
              **summarize_report(results), "images": results}
    output = json.dumps(report, indent=2) + "\n"
    print(output, end="")
    if args.json:
        args.json.write_text(output, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
