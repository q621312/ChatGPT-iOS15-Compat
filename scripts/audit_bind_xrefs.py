#!/usr/bin/env python3
"""Map AArch64 code references to selected chained dyld bind slots.

The scanner streams llvm-objdump output and tracks short ADRP-to-load/store
sequences. It reports static code xrefs, not execution or call reachability.
"""
from __future__ import annotations

import argparse
import bisect
import json
import re
import struct
import subprocess
from collections import defaultdict
from pathlib import Path

try:
    from .audit_chained_imports import parse_chained_imports, decode_chained_bind_sites
except ImportError:
    from audit_chained_imports import parse_chained_imports, decode_chained_bind_sites

LC_SEGMENT_64 = 0x19
LC_FUNCTION_STARTS = 0x26

FUNCTION_RE = re.compile(r"^\s*(?:0x)?([0-9a-fA-F]{4,16}) <([^>]+)>:\s*$")
ADDRESS_RE = re.compile(r"^\s*(?:0x)?([0-9a-fA-F]{4,16}):\s*(.*)$")
ADRP_RE = re.compile(r"\badrp\s+(x[0-9]+),.*?;\s*(0x[0-9a-fA-F]+)\b", re.IGNORECASE)
ADRP_DIRECT_RE = re.compile(r"\badrp\s+(x[0-9]+),\s*(0x[0-9a-fA-F]+)\b", re.IGNORECASE)
ACCESS_RE = re.compile(
    r"\b(ldr|str|ldur|stur)\s+(?:x[0-9]+|w[0-9]+),\s*\[(x[0-9]+)(?:,\s*#(0x[0-9a-fA-F]+|[0-9]+))?\]",
    re.IGNORECASE,
)
DESTINATION_WRITERS = {
    "adr", "adrp", "add", "adds", "sub", "subs", "mov", "movz", "movn",
    "movk", "orr", "eor", "and", "ands", "lsl", "lsr", "asr", "ubfx",
    "sbfx", "sxtw", "uxtw", "ldr", "ldur", "ldrb", "ldrh", "ldrsb",
    "ldrsh", "ldrsw", "ldp", "ldnp", "csel", "csinc", "csinv", "csneg",
    "cset", "madd", "msub", "mul", "mneg", "fmov", "fcvt", "scvtf", "ucvtf",
}
CALLER_SAVED = {f"x{i}" for i in range(19)}


def _read_uleb128(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while offset < len(data):
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, offset
        shift += 7
        if shift > 63:
            raise ValueError("LC_FUNCTION_STARTS ULEB128 value is too large")
    raise ValueError("truncated LC_FUNCTION_STARTS ULEB128 value")


def parse_function_starts(raw: bytes) -> list[int]:
    """Decode LC_FUNCTION_STARTS into absolute VM addresses (names may be stripped)."""
    if len(raw) < 32 or struct.unpack_from("<I", raw, 0)[0] != 0xFEEDFACF:
        return []
    ncmds, sizeofcmds = struct.unpack_from("<II", raw, 16)
    command_end = 32 + sizeofcmds
    if command_end > len(raw):
        raise ValueError("Mach-O load commands exceed file")
    text_vmaddr = None
    function_data = None
    cursor = 32
    for _ in range(ncmds):
        if cursor + 8 > command_end:
            raise ValueError("truncated Mach-O load command")
        command, command_size = struct.unpack_from("<II", raw, cursor)
        if command_size < 8 or cursor + command_size > command_end:
            raise ValueError("invalid Mach-O load command size")
        if command == LC_SEGMENT_64 and command_size >= 72:
            name = raw[cursor + 8:cursor + 24].split(b"\\0", 1)[0].decode("ascii", "replace")
            vmaddr = struct.unpack_from("<Q", raw, cursor + 24)[0]
            if name == "__TEXT":
                text_vmaddr = vmaddr
        elif command == LC_FUNCTION_STARTS and command_size >= 16:
            function_data = struct.unpack_from("<II", raw, cursor + 8)
        cursor += command_size
    if text_vmaddr is None or function_data is None:
        return []
    dataoff, datasize = function_data
    if dataoff + datasize > len(raw):
        raise ValueError("LC_FUNCTION_STARTS payload exceeds Mach-O file")
    payload = raw[dataoff:dataoff + datasize]
    starts = []
    address = text_vmaddr
    offset = 0
    while offset < len(payload):
        delta, offset = _read_uleb128(payload, offset)
        if delta == 0:
            break
        address += delta
        starts.append(address)
    return starts


def scan_slot_references(lines, slots: dict[tuple[int, int], list[dict]], function_starts: list[int] | None = None) -> dict:
    """Find load/store instructions referencing any exact (ADRP page, slot offset)."""
    pending: dict[str, tuple[int, int]] = {}
    hits = []
    instruction_lines = 0
    current_function = None
    current_function_address = None
    function_start_index = -1
    for line in lines:
        function_match = FUNCTION_RE.match(line)
        if function_match:
            current_function_address = f"0x{int(function_match.group(1), 16):x}"
            current_function = function_match.group(2)
            continue
        match = ADDRESS_RE.match(line)
        if not match:
            continue
        instruction_lines += 1
        address, raw = match.groups()
        current_value = int(address, 16)
        current = f"0x{current_value:x}"
        if function_starts:
            while (function_start_index + 1 < len(function_starts)
                   and function_starts[function_start_index + 1] <= current_value):
                function_start_index += 1
            if function_start_index >= 0:
                start = function_starts[function_start_index]
                current_function_address = f"0x{start:x}"
                current_function = f"sub_{start:x} (LC_FUNCTION_STARTS)"
        columns = raw.split("\t")
        assembly = (f"{columns[-2].strip()} {columns[-1].strip()}"
                    if len(columns) >= 3 else raw.strip())
        assembly = assembly.split(";", 1)[0].strip()

        access = ACCESS_RE.search(assembly)
        if access:
            mnemonic, base, offset_text = access.groups()
            base = base.lower()
            offset = int(offset_text, 0) if offset_text else 0
            if base in pending:
                page, _distance = pending[base]
                key = (page, offset)
                if key in slots:
                    for target in slots[key]:
                        hits.append({
                            "instruction": current,
                            "function": current_function,
                            "function_address": current_function_address,
                            "mnemonic": mnemonic.lower(),
                            "slot_vm_address": hex(page + offset),
                            "symbol": target["symbol"],
                            "library": target["library"],
                            "segment": target["segment"],
                        })

        mnemonic_match = re.match(r"([a-z][a-z0-9.]*)\s+(.+)$", assembly, re.IGNORECASE)
        if mnemonic_match:
            mnemonic, operands = mnemonic_match.groups()
            mnemonic = mnemonic.lower()
            if mnemonic in {"bl", "blr"}:
                pending = {reg: value for reg, value in pending.items()
                           if reg not in CALLER_SAVED}
            elif mnemonic in DESTINATION_WRITERS:
                destination = re.match(r"(x[0-9]+|w[0-9]+),", operands, re.IGNORECASE)
                if destination:
                    written = destination.group(1).lower()
                    canonical = "x" + written[1:] if written.startswith("w") else written
                    pending.pop(canonical, None)

        pending = {reg: (page, distance + 1)
                   for reg, (page, distance) in pending.items() if distance < 5}

        adrp = ADRP_RE.search(raw) or ADRP_DIRECT_RE.search(raw)
        if adrp:
            register = adrp.group(1).lower()
            page = int(adrp.group(2), 16) & ~0xFFF
            pending[register] = (page, 0)

    by_library = defaultdict(list)
    by_function = defaultdict(list)
    for hit in hits:
        by_library[hit["library"]].append(hit)
        by_function[(hit["library"], hit["function_address"], hit["function"])].append(hit)
    return {
        "instruction_lines": instruction_lines,
        "reference_count": len(hits),
        "referenced_slot_count": len({hit["slot_vm_address"] for hit in hits}),
        "references_by_library": [
            {"library": library, "reference_count": len(rows),
             "slot_count": len({row["slot_vm_address"] for row in rows})}
            for library, rows in sorted(by_library.items())
        ],
        "references_by_function": [
            {"library": key[0], "function_address": key[1],
             "function": key[2], "reference_count": len(rows),
             "symbols": sorted({row["symbol"] for row in rows})}
            for key, rows in sorted(by_function.items(), key=lambda item: (item[0][0], item[0][1] or "", item[0][2] or ""))
        ],
        "hits": hits,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("macho", type=Path)
    parser.add_argument("--objdump", default="llvm-objdump")
    parser.add_argument("--library", action="append", required=True,
                        help="Dylib basename to scan (repeatable)")
    parser.add_argument("--json", dest="json_path", type=Path)
    args = parser.parse_args()

    raw = args.macho.read_bytes()
    imports = parse_chained_imports(raw)
    if not imports["supported"]:
        parser.error(imports.get("reason", "chained imports unsupported"))
    bind_audit = decode_chained_bind_sites(raw, imports["imports"])
    if not bind_audit["supported"]:
        parser.error(bind_audit.get("reason", "chained bind-site walk unsupported"))

    selected = [site for site in bind_audit["bind_sites"]
                if site["library"].rsplit("/", 1)[-1] in set(args.library)]
    slots: dict[tuple[int, int], list[dict]] = defaultdict(list)
    for site in selected:
        address = int(site["vm_address"], 16)
        slots[(address & ~0xFFF, address & 0xFFF)].append(site)
    print(f"Selected libraries: {', '.join(args.library)}")
    print(f"Selected bind sites: {len(selected)}; unique slots: {len(slots)}")

    process = subprocess.Popen(
        [args.objdump, "--macho", "--disassemble", str(args.macho)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    assert process.stdout is not None
    function_starts = parse_function_starts(raw)
    print(f"LC_FUNCTION_STARTS entries: {len(function_starts)}")
    result = scan_slot_references(
        (raw_line.decode("utf-8", "replace").rstrip("\r\n")
         for raw_line in process.stdout), slots, function_starts
    )
    return_code = process.wait()
    if return_code:
        raise SystemExit(f"llvm-objdump exited with status {return_code}")
    summary = {key: value for key, value in result.items() if key != "hits"}
    print(json.dumps(summary, indent=2))
    for library in args.library:
        rows = [hit for hit in result["hits"]
                if hit["library"].rsplit("/", 1)[-1] == library]
        print(f"\n[{library}] code references={len(rows)}")
        for hit in rows[:40]:
            print(f"  {hit['instruction']}: {hit['mnemonic']} -> "
                  f"{hit['slot_vm_address']} {hit['symbol']}")
        if len(rows) > 40:
            print(f"  ... {len(rows) - 40} more references omitted")
    if args.json_path:
        args.json_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
