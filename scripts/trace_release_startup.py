#!/usr/bin/env python3
"""Run a privacy-preserving startup trace against the pinned public Release IPA.

The IPA is downloaded only inside an ephemeral GitHub Actions runner. This
script extracts three Mach-O images to a temporary directory, runs the
existing read-only audits, and emits only metadata plus branch/load summaries.
It never writes the IPA, extracted images, or full disassembly to the repository
or to an Actions artifact.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import struct
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {
    "core": "Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT",
    "platform": "Payload/ChatGPT.app/Frameworks/OpenAIXPlat.framework/OpenAIXPlat",
}
CORE_TARGETS = [
    "0x98a6ef0", "0x98a6f44", "0x9aeb640", "0x9bfe1a0", "0x9bf33fc",
    "0x976e554", "0x9778970", "0x978fc84", "0x97a610c",
    "0x9ad0aa8", "0x9ad0b50", "0x9ad0b94",
    # Direct callees observed in the first release trace.
    "0x7c674f4", "0x98a67dc", "0x9bf40bc", "0x9bf4098",
    # Run #42: ODC +load helper callees for value construction/replacement.
    "0x9bfe1a0", "0x9bf33fc",
]
PLATFORM_TARGETS = [
    # 26 __init_offsets entries.
    "0x14000", "0x49af0", "0x4a788", "0x4b8d0",
    "0x4faa8", "0x51b54", "0x523a0", "0x56908",
    "0x57450", "0x6ae3c", "0x6cfb0", "0x74460",
    "0x83bd0", "0x84860", "0x84dfc", "0x85fcc",
    "0xca03c", "0x1c3474", "0x619520", "0x649234",
    "0x6e8bd8", "0x7632a4", "0x777730", "0x8e75d4",
    "0x90b528", "0x9197c4",
    # All 18 non-lazy +load IMPs identified in the first trace.
    "0x1b2e0", "0x1c790", "0x4d830", "0x4f868",
    "0x87b10", "0x87c38", "0x87d28", "0x12b158",
    "0x12b284", "0x16ef18", "0x16fc90", "0x193ed4",
    "0x194484", "0x19e34c", "0x1a3048", "0x1a8ce8",
    "0x1ee4b0", "0x84f380",
    # Shared Valdi registration/conversion callees observed in first trace.
    "0xa9ee2c", "0xa9ef04", "0xa9e694", "0xa9f72c",
    "0xa9f720", "0xa9f000", "0xa9fc60", "0xa9b880",
    "0xa9b8e8", "0xd93b4", "0xd8e8c", "0xd8d54",
    "0xa9edfc", "0xa9eb98", "0x10c3f8",
    # Shared +load dispatch and converter-registration targets discovered in pass 2.
    "0x8abb34", "0xda144", "0xa9f7f8", "0x264464", "0x8d9ea0",
    "0xa9ee74", "0xa9ee80", "0xa9ee68", "0xd8f1c", "0xd9864",
    "0x10bda4", "0x10bda8", "0x47b04", "0x10c11c", "0x10c388",
    "0x176d40",
    # Branch/call destinations observed in shared registration and Lottie paths.
    "0x8aba5c", "0xda174", "0xda194", "0xda1b8",
    "0x2644c4", "0xa9f750", "0xaa3300", "0xa9f834",
    # Callback/data-flow callees discovered in pass 4.
    "0xd8df0", "0xa9f900", "0xa9f930", "0xa9f858",
    "0xaa3ea0", "0x10d4a8", "0x10d314", "0xd8b44",
    "0xd963c", "0xd9810", "0xd9774", "0x47c3c",
    "0x542fc", "0xa9ee44", "0xa9edcc",
    # Next-layer call targets from pass 5.
    "0xd99cc", "0xa9ebb0", "0xaa0080", "0xa9f660",
    "0xa9f654", "0x56014", "0x55fb0", "0x49954",
    "0xa9ee20", "0xa9e8b0", "0xa9eea4",
    # Constructor helper and its compact forwarding thunks, exposed by Run #10.
    "0x10bd4c", "0xa9ebd4", "0xa9ebe0",
    # Caller continuation and allocation helper for the nested tagged record.
    "0xd8b44", "0xa9edfc",
    # Post-container-dispatch cleanup/registration continuation observed in Run #13.
    "0x47b04", "0x499a4", "0xa9ee5c", "0xa9ee44", "0xa9edcc",
    # Leaf/helper targets reached by the Run #14 cleanup chain.
    "0xa9e7b4", "0xa9e694", "0xa9ede4",
    # Run #22: trace containing functions for newly found 0xe38 field reads/writes.
    "0x1e1bc4", "0x1e1c14", "0x1e2528", "0x1e25e4",
    "0x1e26bc", "0x1e26f4", "0x1e2714", "0x1e2728", "0x1e6ea8",
]
BRANCH_RE = re.compile(r"\b(bl|blr|br|b(?:\.[a-z]+)?|cbz|cbnz|tbz|tbnz)\s+([^;]+)$")
LOAD_RE = re.compile(r"\b(adrp|add|ldr|ldrsw)\s+([^;]+)$")
DATA_RE = re.compile(r"\b(mov|movz|movk|orr|eor|sub|subs|cmp|tst|ldp|stp|str|stur|ubfx|sxtw|uxtw|lsl)\s+([^;]+)$")


def command(args: list[str], timeout: int = 900) -> str:
    result = subprocess.run(args, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{Path(args[0]).name} exited {result.returncode}")
    return result.stdout


def find_objdump() -> str:
    for name in ("llvm-objdump", "llvm-objdump-20", "llvm-objdump-19",
                 "llvm-objdump-18", "llvm-objdump-17", "llvm-objdump-16",
                 "llvm-objdump-15", "llvm-objdump-14"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError("llvm-objdump is not installed")


def parse_disassembly_header(line: str) -> str | None:
    """Return the requested address only for a real disassembly header."""
    match = re.match(
        r"## (0x[0-9a-fA-F]+) \((?:function=0x[0-9a-fA-F]+|window=0x[0-9a-fA-F]+|size=\d+), size=\d+\)",
        line,
    )
    if match:
        return match.group(1)
    # Legacy exact-function header used a single size field.
    legacy = re.match(r"## (0x[0-9a-fA-F]+) \(size=\d+\)", line)
    return legacy.group(1) if legacy else None


def print_disassembly_summary(image: Path, addresses: list[str],
                              objdump: str, label: str) -> None:
    tool = ROOT / "scripts" / "disassemble_macho_functions.py"
    output = command([
        sys.executable, str(tool), str(image), *addresses,
        "--objdump", objdump, "--max-bytes", "8192", "--containing-function",
        "--fallback-window", "256",
    ])
    current = None
    summaries: dict[str, list[str]] = {}
    for line in output.splitlines():
        header_address = parse_disassembly_header(line)
        if header_address:
            current = header_address
            summaries[current] = []
            continue
        if current is None:
            continue
        # Preserve the complete instruction stream for the small set of
        # unresolved field-provenance functions. The filtered summary below is
        # useful for broad scans, but can omit register moves needed for dataflow.
        full_capture = {"0x9aeb640", "0x9bfe1a0", "0x9bf33fc", "0x1e1bc4", "0x1e1c14",
                        "0x1e2528", "0x1e25e4", "0x1e26bc",
                        "0x1e26f4", "0x1e2714", "0x1e2728", "0x1e6ea8",
                        "0x1e24dc", "0x1e26a8"}
        if current in full_capture and line.strip():
            summaries[current].append(line.strip())
            continue
        branch = BRANCH_RE.search(line)
        load = LOAD_RE.search(line)
        data = DATA_RE.search(line)
        if branch:
            summaries[current].append(f"{branch.group(1)} {branch.group(2).strip()}")
        elif load and current in {"0x98a6ef0", "0x98a6f44", "0x9aeb640",
                                  "0xa9ee2c", "0xa9ef04", "0xa9e694",
                                  "0xa9f72c", "0xa9f720", "0xa9f000",
                                  "0xa9fc60", "0xa9b880", "0xa9b8e8",
                                  "0xd93b4", "0xd8e8c", "0xd8d54",
                                  "0xa9edfc", "0xa9eb98", "0x10c3f8",
                                  "0x8abb34", "0xda144", "0xa9f7f8",
                                  "0x264464", "0x8d9ea0", "0xa9ee74",
                                  "0xa9ee80", "0xa9ee68", "0xd8f1c",
                                  "0xd9864", "0x10bda4", "0x10bda8", "0x10bd4c", "0xa9ebd4", "0xa9ebe0",
                                  "0x47b04", "0x10c11c", "0x10c388", "0xd8b44", "0xa9edfc",
                                  "0xa9e7b4", "0xa9e694", "0xa9ede4",
                                  "0x176d40", "0x8aba5c", "0xda174",
                                  "0xda194", "0xda1b8", "0x2644c4",
                                  "0xa9f750", "0xaa3300", "0xa9f834",
                                  "0xd9864", "0xd99cc", "0xd963c",
                                  "0xd9774", "0xd9810", "0xd8df0", "0x9aeb640",
                                  "0x1e1bc4", "0x1e1c14", "0x1e2528", "0x1e25e4",
                                  "0x1e26bc", "0x1e26f4", "0x1e2714", "0x1e2728", "0x1e6ea8",
                                  "0x8aba5c", "0x10c11c", "0x9bfe1a0", "0x9bf33fc"}:
            summaries[current].append(f"{load.group(1)} {load.group(2).strip()}")
        elif data and current in {"0xd8f1c", "0xd8b44", "0xd9864",
                                  "0xd99cc", "0xd963c", "0xd9774",
                                  "0xd9810", "0xd8df0", "0x10bd4c", "0xa9edfc", "0xa9ebb0",
                                  "0xa9e7b4", "0xa9e694", "0xa9ede4", "0x9aeb640",
                                  "0x1e1bc4", "0x1e1c14", "0x1e2528", "0x1e25e4",
                                  "0x1e26bc", "0x1e26f4", "0x1e2714", "0x1e2728", "0x1e6ea8"}:
            summaries[current].append(f"{data.group(1)} {data.group(2).strip()}")
    print(f"\n[{label}] selected function control-flow / indirect-load summary")
    for address in addresses:
        rows = summaries.get(address)
        if rows is None:
            print(f"  {address}: no exact LC_FUNCTION_STARTS match or disassembly unavailable")
        elif not rows:
            print(f"  {address}: no branch/load instructions captured")
        else:
            print(f"  {address}:")
            limit = 160 if address in {"0x1e1bc4", "0x1e1c14", "0x1e2528",
                                      "0x1e25e4", "0x1e26bc", "0x1e26f4",
                                      "0x1e2714", "0x1e2728", "0x1e6ea8",
                                      "0x1e24dc", "0x1e26a8"}
        if "selector-reference caller functions" in label:
            full_capture.update(addresses) else (128 if address in {"0xd8f1c", "0xd8b44", "0xa9edfc"} else (48 if address in {"0x98a6ef0", "0x9aeb640", "0xa9ee2c",
                                      "0xa9ef04", "0xa9e694", "0xa9f72c",
                                      "0xa9f720", "0xa9f000", "0xa9fc60",
                                      "0xa9b880", "0xa9b8e8", "0xd93b4",
                                      "0xd8e8c", "0xd8d54", "0xa9edfc",
                                      "0xa9eb98", "0x10c3f8", "0x8abb34",
                                      "0xda144", "0xa9f7f8", "0x264464",
                                      "0x8d9ea0", "0xa9ee74", "0xa9ee80",
                                      "0xa9ee68", "0xd8f1c", "0xd9864",
                                      "0x10bda4", "0x10bda8", "0x47b04",
                                      "0x10c11c", "0x10c388", "0x176d40",
                                      "0x8aba5c", "0xda174", "0xda194",
                                      "0xda1b8", "0x2644c4", "0xa9f750",
                                      "0xaa3300", "0xa9f834", "0xd9864", "0xd99cc",
                                      "0xd963c", "0xd9774", "0xd9810",
                                      "0xd8df0", "0x8aba5c", "0x10c11c",
                                      "0xd8f1c", "0xd8b44", "0x10bd4c", "0xa9edfc", "0xa9ebb0",
                                      "0xa9e7b4", "0xa9e694", "0xa9ede4"} else 24))
            for row in rows[:limit]:
                print(f"    {row}")


def print_offset_reference_scan(image: Path, objdump: str, label: str,
                               offsets: tuple[str, ...], limit: int = 100) -> None:
    """Stream disassembly and report offset tokens without requiring an address format."""
    process = subprocess.Popen(
        [objdump, "--macho", "--disassemble", str(image)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    assert process.stdout is not None
    address_re = re.compile(r"^\s*(?:0x)?([0-9a-fA-F]{8,16}):\s*(.*)$")
    patterns = tuple(
        re.compile(r"(?<![0-9a-fA-F])#?" + re.escape(value) +
                   r"(?![0-9a-fA-F])", re.IGNORECASE)
        for value in offsets
    )
    instruction_lines = 0
    hits: list[tuple[str, str]] = []
    for raw_line in process.stdout:
        line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
        match = address_re.match(line)
        if match:
            instruction_lines += 1
            address, instruction = match.groups()
            searchable = instruction
            rendered_address = f"0x{int(address, 16):x}"
        else:
            # LLVM builds differ in whether instruction addresses carry a 0x
            # prefix or include raw-byte columns. Do not silently discard a
            # candidate line solely because its address layout differs.
            if ":" not in line:
                continue
            prefix, searchable = line.split(":", 1)
            if not re.fullmatch(r"\s*(?:0x)?[0-9a-fA-F]{4,16}\s*", prefix):
                continue
            instruction_lines += 1
            rendered_address = prefix.strip()
        if any(pattern.search(searchable) for pattern in patterns):
            hits.append((rendered_address, searchable.strip()))
    return_code = process.wait()
    if return_code:
        raise RuntimeError(f"llvm-objdump offset scan exited {return_code}")
    print(f"\n[{label}] selected structure-offset reference sites")
    print(f"  searched offsets: {', '.join(offsets)}; "
          f"instruction_lines={instruction_lines}; matches={len(hits)}")
    for address, instruction in hits[:limit]:
        print(f"  {address}: {instruction}")
    if len(hits) > limit:
        print(f"  ... {len(hits) - limit} additional matches omitted")
    if instruction_lines == 0:
        print("  WARNING: no disassembly instruction lines recognized; scan is inconclusive")


def find_global_slot_references(lines, page: str, slot_offset: str) -> tuple[int, list[tuple[str, str]]]:
    """Find nearby ADRP-based slot accesses without crossing base-register clobbers."""
    address_re = re.compile(r"^\s*(?:0x)?([0-9a-fA-F]{4,16}):\s*(.*)$")
    adrp_re = re.compile(
        r"\badrp\s+(x[0-9]+),.*(?:0x)?" + re.escape(page) + r"\b",
        re.IGNORECASE,
    )
    slot_re = re.compile(
        r"\b(?:ldr|str|ldur|stur)\s+(?:x[0-9]+|w[0-9]+),\s*\["
        r"(x[0-9]+),\s*#" + re.escape(slot_offset) + r"\]",
        re.IGNORECASE,
    )
    destination_writers = {
        "adr", "adrp", "add", "adds", "sub", "subs", "mov", "movz",
        "movn", "movk", "orr", "eor", "and", "ands", "lsl", "lsr",
        "asr", "ubfx", "sbfx", "sxtw", "uxtw", "ldr", "ldur",
        "ldrb", "ldrh", "ldrsb", "ldrsh", "ldrsw", "ldp", "ldnp",
        "csel", "csinc", "csinv", "csneg", "cset", "madd", "msub",
        "mul", "mneg", "fmov", "fcvt", "scvtf", "ucvtf",
    }
    caller_saved = {f"x{i}" for i in range(19)}
    pending: list[tuple[str, str, int]] = []
    hits: list[tuple[str, str]] = []
    instruction_lines = 0
    for line in lines:
        match = address_re.match(line)
        if not match:
            continue
        instruction_lines += 1
        address, raw_instruction = match.groups()
        current_address = f"0x{int(address, 16):x}"
        columns = raw_instruction.split("\t")
        if len(columns) >= 3:
            assembly = f"{columns[-2].strip()} {columns[-1].strip()}"
        else:
            assembly = raw_instruction.strip()
        assembly = assembly.split(";", 1)[0].strip()

        # Check this instruction against the incoming ADRP state first.
        slot = slot_re.search(assembly)
        if slot:
            base = slot.group(1).lower()
            if any(reg == base and distance < 5
                   for reg, _adrp_address, distance in pending):
                hits.append((current_address, assembly))

        # Then invalidate any old base register overwritten by this instruction.
        mnemonic_match = re.match(r"([a-z][a-z0-9.]*)\s+(.+)$", assembly, re.IGNORECASE)
        if mnemonic_match:
            mnemonic, operands = mnemonic_match.groups()
            mnemonic = mnemonic.lower()
            if mnemonic in {"bl", "blr"}:
                pending = [(reg, addr, distance) for reg, addr, distance in pending
                           if reg not in caller_saved]
            elif mnemonic in destination_writers:
                destination = re.match(r"(x[0-9]+|w[0-9]+),", operands, re.IGNORECASE)
                if destination:
                    written = destination.group(1).lower()
                    canonical = "x" + written[1:] if written.startswith("w") else written
                    pending = [(reg, addr, distance) for reg, addr, distance in pending
                               if reg != canonical]
        pending = [(reg, addr, distance + 1)
                   for reg, addr, distance in pending if distance < 5]

        # Add ADRP after processing its own destination write.
        adrp = adrp_re.search(raw_instruction)
        if adrp:
            base_register = adrp.group(1).lower()
            pending = [(reg, addr, distance) for reg, addr, distance in pending
                       if reg != base_register]
            pending.append((base_register, current_address, 0))
    return instruction_lines, hits

def find_global_slot_references_many(
    lines, page: str, slot_offsets: list[str]
) -> tuple[int, dict[str, list[tuple[str, str]]]]:
    """Scan one disassembly stream for several exact slots on the same ADRP page."""
    address_re = re.compile(r"^\s*(?:0x)?([0-9a-fA-F]{4,16}):\s*(.*)$")
    adrp_re = re.compile(
        r"\badrp\s+(x[0-9]+),.*(?:0x)?" + re.escape(page) + r"\b",
        re.IGNORECASE,
    )
    slot_patterns = {
        offset: re.compile(
            r"\b(?:ldr|str|ldur|stur)\s+(?:x[0-9]+|w[0-9]+),\s*\["
            r"(x[0-9]+),\s*#" + re.escape(offset) + r"\]",
            re.IGNORECASE,
        )
        for offset in slot_offsets
    }
    destination_writers = {
        "adr", "adrp", "add", "adds", "sub", "subs", "mov", "movz",
        "movn", "movk", "orr", "eor", "and", "ands", "lsl", "lsr",
        "asr", "ubfx", "sbfx", "sxtw", "uxtw", "ldr", "ldur",
        "ldrb", "ldrh", "ldrsb", "ldrsh", "ldrsw", "ldp", "ldnp",
        "csel", "csinc", "csinv", "csneg", "cset", "madd", "msub",
        "mul", "mneg", "fmov", "fcvt", "scvtf", "ucvtf",
    }
    caller_saved = {f"x{i}" for i in range(19)}
    pending: list[tuple[str, str, int]] = []
    hits = {offset: [] for offset in slot_offsets}
    instruction_lines = 0
    for line in lines:
        match = address_re.match(line)
        if not match:
            continue
        instruction_lines += 1
        address, raw_instruction = match.groups()
        current_address = f"0x{int(address, 16):x}"
        columns = raw_instruction.split("\t")
        assembly = (f"{columns[-2].strip()} {columns[-1].strip()}"
                    if len(columns) >= 3 else raw_instruction.strip())
        assembly = assembly.split(";", 1)[0].strip()

        for offset, pattern in slot_patterns.items():
            slot = pattern.search(assembly)
            if slot:
                base = slot.group(1).lower()
                if any(reg == base and distance < 5
                       for reg, _adrp_address, distance in pending):
                    hits[offset].append((current_address, assembly))

        mnemonic_match = re.match(r"([a-z][a-z0-9.]*)\s+(.+)$", assembly, re.IGNORECASE)
        if mnemonic_match:
            mnemonic, operands = mnemonic_match.groups()
            mnemonic = mnemonic.lower()
            if mnemonic in {"bl", "blr"}:
                pending = [(reg, addr, distance) for reg, addr, distance in pending
                           if reg not in caller_saved]
            elif mnemonic in destination_writers:
                destination = re.match(r"(x[0-9]+|w[0-9]+),", operands, re.IGNORECASE)
                if destination:
                    written = destination.group(1).lower()
                    canonical = "x" + written[1:] if written.startswith("w") else written
                    pending = [(reg, addr, distance) for reg, addr, distance in pending
                               if reg != canonical]
        pending = [(reg, addr, distance + 1)
                   for reg, addr, distance in pending if distance < 5]
        adrp = adrp_re.search(raw_instruction)
        if adrp:
            base_register = adrp.group(1).lower()
            pending = [(reg, addr, distance) for reg, addr, distance in pending
                       if reg != base_register]
            pending.append((base_register, current_address, 0))
    return instruction_lines, hits


def summarize_global_slot_hits(hits: list[tuple[str, str]]) -> tuple[int, int, int]:
    """Count global-slot reads, writes, and unclassified accesses."""
    reads = writes = other = 0
    for _address, instruction in hits:
        mnemonic = instruction.split(None, 1)[0].lower()
        if mnemonic in {"ldr", "ldur"}:
            reads += 1
        elif mnemonic in {"str", "stur"}:
            writes += 1
        else:
            other += 1
    return reads, writes, other


def inspect_vm_address(image: Path, address: int) -> dict:
    """Locate a VM address in a thin arm64 Mach-O segment/section and read file-backed bytes."""
    raw = image.read_bytes()
    if len(raw) < 32:
        raise RuntimeError("Mach-O image is too small")
    magic, cpu_type, _, _, ncmds, _, _, _ = struct.unpack_from("<IiiIIIII", raw, 0)
    if magic != 0xFEEDFACF or cpu_type != 0x0100000C:
        raise RuntimeError("address inspection supports thin little-endian arm64 Mach-O only")
    cursor = 32
    result = None
    chained_fixups = False
    for _ in range(ncmds):
        if cursor + 8 > len(raw):
            raise RuntimeError("truncated Mach-O load command")
        command, command_size = struct.unpack_from("<II", raw, cursor)
        if command_size < 8 or cursor + command_size > len(raw):
            raise RuntimeError("malformed Mach-O load command")
        if command == 0x80000034:
            chained_fixups = True
        if command == 0x19 and command_size >= 72:
            segname = raw[cursor + 8:cursor + 24].split(b"\0", 1)[0].decode("ascii", "replace")
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", raw, cursor + 24)
            if vmaddr <= address < vmaddr + vmsize:
                file_offset = fileoff + (address - vmaddr)
                file_backed = address < vmaddr + filesize
                section_name = None
                section_cursor = cursor + 72
                nsects = struct.unpack_from("<I", raw, cursor + 64)[0]
                for _section in range(nsects):
                    if section_cursor + 80 > cursor + command_size:
                        break
                    sectname = raw[section_cursor:section_cursor + 16].split(b"\0", 1)[0].decode("ascii", "replace")
                    sec_segname = raw[section_cursor + 16:section_cursor + 32].split(b"\0", 1)[0].decode("ascii", "replace")
                    sec_addr, sec_size = struct.unpack_from("<QQ", raw, section_cursor + 32)
                    if sec_segname == segname and sec_addr <= address < sec_addr + sec_size:
                        section_name = sectname
                        break
                    section_cursor += 80
                sample = raw[file_offset:file_offset + 16] if file_backed and file_offset < len(raw) else b""
                result = {
                    "segment": segname,
                    "section": section_name,
                    "segment_vm_address": hex(vmaddr),
                    "segment_offset": hex(address - vmaddr),
                    "vm_address": hex(address),
                    "file_offset": hex(file_offset) if file_backed else None,
                    "file_backed": file_backed,
                    "bytes": sample.hex(),
                    "raw_u64": hex(struct.unpack_from("<Q", sample, 0)[0]) if len(sample) >= 8 else None,
                    "has_chained_fixups": chained_fixups,
                }
        cursor += command_size
    if result is None:
        return {"vm_address": hex(address), "mapped": False, "has_chained_fixups": chained_fixups}
    result["has_chained_fixups"] = chained_fixups
    return {"mapped": True, **result}



def inspect_vm_cstring(image: Path, address: int, limit: int = 256) -> dict:
    """Read a bounded NUL-terminated string from a file-backed Mach-O VM address."""
    raw = image.read_bytes()
    if len(raw) < 32:
        raise RuntimeError("Mach-O image is too small")
    magic, cpu_type, _, _, ncmds, _, _, _ = struct.unpack_from("<IiiIIIII", raw, 0)
    if magic != 0xFEEDFACF or cpu_type != 0x0100000C:
        raise RuntimeError("string inspection supports thin little-endian arm64 Mach-O only")
    cursor = 32
    for _ in range(ncmds):
        command, command_size = struct.unpack_from("<II", raw, cursor)
        if command_size < 8 or cursor + command_size > len(raw):
            raise RuntimeError("malformed Mach-O load command")
        if command == 0x19 and command_size >= 72:
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", raw, cursor + 24)
            if vmaddr <= address < vmaddr + min(vmsize, filesize):
                offset = fileoff + address - vmaddr
                chunk = raw[offset:min(offset + limit, fileoff + filesize)]
                end = chunk.find(b"\0")
                if end < 0:
                    return {"mapped": True, "file_offset": hex(offset),
                            "terminated": False, "bytes": chunk.hex(),
                            "text": chunk.decode("utf-8", "replace")}
                value = chunk[:end]
                return {"mapped": True, "file_offset": hex(offset),
                        "terminated": True, "bytes": value.hex(),
                        "text": value.decode("utf-8", "replace")}
        cursor += command_size
    return {"mapped": False, "address": hex(address)}



def _signed(value: int, bits: int) -> int:
    sign = 1 << (bits - 1)
    return (value ^ sign) - sign


def chained_rebase_target(pointer: int, pointer_format: int, image_base: int) -> int | None:
    """Resolve a non-authenticated chained rebase to a VM address."""
    if pointer_format == 6:  # DYLD_CHAINED_PTR_64_OFFSET
        return image_base + (pointer & ((1 << 36) - 1))
    if pointer_format == 2:  # DYLD_CHAINED_PTR_64
        target = pointer & ((1 << 36) - 1)
        high8 = (pointer >> 36) & 0xFF
        return target | (high8 << 56)
    return None


def inspect_chained_fixup(image: Path, address: int) -> dict:
    """Decode the chained fixup covering one VM address in a thin arm64 Mach-O."""
    raw = image.read_bytes()
    magic, cpu_type, _, _, ncmds, _, _, _ = struct.unpack_from("<IiiIIIII", raw, 0)
    if magic != 0xFEEDFACF or cpu_type != 0x0100000C:
        raise RuntimeError("chained-fixup inspection supports thin little-endian arm64 Mach-O only")

    segments: list[dict] = []
    dylibs: list[str] = []
    fixups = None
    cursor = 32
    for _ in range(ncmds):
        command, command_size = struct.unpack_from("<II", raw, cursor)
        if command_size < 8 or cursor + command_size > len(raw):
            raise RuntimeError("malformed Mach-O load command")
        if command == 0x19 and command_size >= 72:
            name = raw[cursor + 8:cursor + 24].split(b"\0", 1)[0].decode("ascii", "replace")
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", raw, cursor + 24)
            segments.append({"name": name, "vmaddr": vmaddr, "vmsize": vmsize,
                             "fileoff": fileoff, "filesize": filesize})
        elif command in {0x0C, 0x80000018, 0x8000001F, 0x80000023, 0x20}:
            name_offset = struct.unpack_from("<I", raw, cursor + 8)[0]
            name_start = cursor + name_offset
            name_end = raw.find(b"\0", name_start, cursor + command_size)
            if name_end >= 0:
                dylibs.append(raw[name_start:name_end].decode("utf-8", "replace"))
        elif command == 0x80000034:
            dataoff, datasize = struct.unpack_from("<II", raw, cursor + 8)
            fixups = (dataoff, datasize)
        cursor += command_size

    segment_index = next((i for i, seg in enumerate(segments)
                          if seg["vmaddr"] <= address < seg["vmaddr"] + seg["vmsize"]), None)
    if segment_index is None:
        return {"found": False, "reason": "address is not in a segment"}
    if fixups is None:
        return {"found": False, "reason": "LC_DYLD_CHAINED_FIXUPS is absent"}
    dataoff, datasize = fixups
    end = dataoff + datasize
    if end > len(raw) or datasize < 28:
        raise RuntimeError("chained-fixups payload is truncated")
    version, starts_offset, imports_offset, symbols_offset, imports_count, imports_format, symbols_format = struct.unpack_from(
        "<7I", raw, dataoff
    )
    if version != 0:
        return {"found": False, "reason": f"unsupported chained-fixups version {version}"}
    starts_base = dataoff + starts_offset
    seg_count = struct.unpack_from("<I", raw, starts_base)[0]
    if segment_index >= seg_count or starts_base + 4 + seg_count * 4 > end:
        return {"found": False, "reason": "target segment has no valid chained-starts entry"}
    info_offset = struct.unpack_from("<I", raw, starts_base + 4 + segment_index * 4)[0]
    if info_offset == 0:
        return {"found": False, "reason": "target segment has no chained starts"}
    info = starts_base + info_offset
    size, page_size, pointer_format = struct.unpack_from("<IHH", raw, info)
    if size < 22 or info + size > end or page_size == 0:
        raise RuntimeError("chained-starts-in-segment structure is malformed")
    page_count = struct.unpack_from("<H", raw, info + 20)[0]
    page_array = info + 22
    if page_array + page_count * 2 > info + size:
        raise RuntimeError("chained page-start array is truncated")
    segment = segments[segment_index]
    page_index = (address - segment["vmaddr"]) // page_size
    page_offset = (address - segment["vmaddr"]) % page_size
    if page_index >= page_count:
        return {"found": False, "reason": "target page is outside chained-starts page array"}
    start_value = struct.unpack_from("<H", raw, page_array + page_index * 2)[0]
    if start_value == 0xFFFF:
        return {"found": False, "reason": "target page has no chained pointers"}
    starts = []
    if start_value & 0x8000:
        overflow_index = start_value & 0x7FFF
        # MULTI entries store an absolute index into the combined page_start[]
        # array (the per-page entries followed by overflow entries).
        while True:
            if overflow_index < page_count:
                raise RuntimeError("multi-start index points into the per-page array")
            pos = page_array + overflow_index * 2
            if pos + 2 > info + size:
                raise RuntimeError("multi-start overflow list is truncated")
            entry = struct.unpack_from("<H", raw, pos)[0]
            starts.append(entry & 0x7FFF)
            overflow_index += 1
            if entry & 0x8000:
                break
    else:
        starts.append(start_value)

    formats = {1: "DYLD_CHAINED_PTR_ARM64E", 2: "DYLD_CHAINED_PTR_64",
               6: "DYLD_CHAINED_PTR_64_OFFSET", 9: "DYLD_CHAINED_PTR_ARM64E_USERLAND",
               12: "DYLD_CHAINED_PTR_ARM64E_USERLAND24"}
    if pointer_format not in formats:
        return {"found": False, "reason": f"unsupported pointer format {pointer_format}",
                "pointer_format": pointer_format}

    target_file_offset = segment["fileoff"] + address - segment["vmaddr"]
    decoded = None
    for start in starts:
        chain_offset = start
        for _ in range(page_size // 4 + 1):
            file_offset = segment["fileoff"] + page_index * page_size + chain_offset
            if file_offset + 8 > len(raw):
                raise RuntimeError("chained pointer extends beyond file")
            pointer = struct.unpack_from("<Q", raw, file_offset)[0]
            # Decode the link field for every node in the chain, not only the
            # requested slot. Otherwise traversal to a later pointer references
            # an uninitialized next_count and aborts the real-image trace.
            if pointer_format in {2, 6}:
                bind = bool(pointer >> 63)
                auth = False
                ordinal = pointer & 0xFFFFFF
                next_count = (pointer >> 51) & 0xFFF
                pointer_addend = _signed((pointer >> 24) & 0xFF, 8)
            else:
                auth = bool((pointer >> 63) & 1)
                bind = bool((pointer >> 62) & 1)
                ordinal_bits = 24 if pointer_format == 12 else 16
                ordinal = pointer & ((1 << ordinal_bits) - 1)
                next_count = (pointer >> 51) & 0x7FF
                pointer_addend = 0 if auth else _signed((pointer >> 32) & 0x7FFFF, 19)
            if file_offset == target_file_offset:
                decoded = {"found": True, "pointer_format": pointer_format,
                           "pointer_format_name": formats[pointer_format],
                           "bind": bind, "authenticated": auth,
                           "import_ordinal": ordinal if bind else None,
                           "pointer_raw": hex(pointer), "next": next_count,
                           "pointer_addend": pointer_addend,
                           "page_index": page_index, "page_offset": hex(page_offset)}
                break
            if next_count == 0:
                break
            stride = 8 if pointer_format in {1, 9, 12} else 4
            chain_offset += next_count * stride
        if decoded:
            break
    if decoded is None:
        return {"found": False, "reason": "target address was not reached by any chain start",
                "pointer_format": pointer_format, "pointer_format_name": formats[pointer_format],
                "page_index": page_index, "page_offset": hex(page_offset)}
    if not decoded["bind"]:
        image_base = min(seg["vmaddr"] for seg in segments)
        target_address = chained_rebase_target(
            int(decoded["pointer_raw"], 16), pointer_format, image_base,
        )
        return {**decoded, "reason": "target is a rebase, not an import bind",
                "image_base": hex(image_base),
                "rebase_target_vm_address": hex(target_address) if target_address is not None else None}

    ordinal = decoded["import_ordinal"]
    if ordinal >= imports_count:
        return {**decoded, "reason": f"import ordinal {ordinal} exceeds imports_count {imports_count}",
                "imports_count": imports_count}
    imports_base = dataoff + imports_offset
    if imports_format == 1:
        value = struct.unpack_from("<I", raw, imports_base + ordinal * 4)[0]
        library_ordinal = _signed(value & 0xFF, 8)
        weak_import = bool((value >> 8) & 1)
        name_offset = value >> 9
        import_addend = 0
    elif imports_format == 2:
        value, import_addend = struct.unpack_from("<Ii", raw, imports_base + ordinal * 8)
        library_ordinal = _signed(value & 0xFF, 8)
        weak_import = bool((value >> 8) & 1)
        name_offset = value >> 9
    elif imports_format == 3:
        value, import_addend = struct.unpack_from("<Qq", raw, imports_base + ordinal * 16)
        library_ordinal = _signed(value & 0xFFFF, 16)
        weak_import = bool((value >> 16) & 1)
        name_offset = value >> 32
    else:
        return {**decoded, "reason": f"unsupported chained import format {imports_format}"}

    symbols = raw[dataoff + symbols_offset:end]
    if symbols_format == 1:
        symbols = zlib.decompress(symbols)
    elif symbols_format != 0:
        return {**decoded, "reason": f"unsupported symbols format {symbols_format}"}
    name_end = symbols.find(b"\0", name_offset)
    if name_offset >= len(symbols) or name_end < 0:
        raise RuntimeError("chained import symbol name offset is invalid")
    symbol = symbols[name_offset:name_end].decode("utf-8", "replace")
    if library_ordinal == 0:
        library = "SELF"
    elif library_ordinal == -1:
        library = "MAIN_EXECUTABLE"
    elif library_ordinal == -2:
        library = "FLAT_LOOKUP"
    elif library_ordinal == -3:
        library = "WEAK_LOOKUP"
    elif 1 <= library_ordinal <= len(dylibs):
        library = dylibs[library_ordinal - 1]
    else:
        library = f"UNKNOWN_ORDINAL_{library_ordinal}"
    return {**decoded, "imports_count": imports_count, "imports_format": imports_format,
            "library_ordinal": library_ordinal, "library": library,
            "weak_import": weak_import, "symbol": symbol, "import_addend": import_addend}


def select_bind_info_lines(lines, segment: str, segment_offset: str,
                           vm_address: str) -> tuple[list[str], list[str]]:
    """Return bind-table lines that identify the target segment offset or VM address."""
    preview: list[str] = []
    matches: list[str] = []
    needles = {segment_offset.lower(), vm_address.lower()}
    for line in lines:
        stripped = line.strip()
        if len(preview) < 16 and stripped:
            preview.append(stripped)
        lowered = stripped.lower()
        exact_offset = any(
            re.search(r"(?<![0-9a-f])" + re.escape(needle) + r"(?![0-9a-f])", lowered)
            for needle in needles if needle
        )
        if segment.lower() in lowered and exact_offset:
            matches.append(stripped)
    return preview, matches


def print_bind_info_for_slot(image: Path, objdump: str, location: dict) -> None:
    """Ask LLVM objdump for Mach-O bind information and isolate the target GOT slot."""
    if not location.get("mapped"):
        print("[dyld bind] skipped: target VM address is not mapped")
        return
    process = subprocess.Popen(
        [objdump, "--macho", "--bind", str(image)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    assert process.stdout is not None
    preview, matches = select_bind_info_lines(
        (raw.decode("utf-8", errors="replace").rstrip("\r\n")
         for raw in process.stdout),
        location["segment"], location.get("segment_offset", ""),
        location["vm_address"],
    )
    return_code = process.wait()
    print("\n[dyld bind] LLVM bind-table lookup for ODC GOT slot")
    print(f"  segment={location['segment']} segment_offset={location.get('segment_offset')} "
          f"vm_address={location['vm_address']} exit={return_code}")
    if matches:
        for line in matches[:20]:
            print("  " + line)
    else:
        print("  no exact matching bind-table line; output preview:")
        for line in preview[:16]:
            print("  " + line)
        if return_code:
            print("  WARNING: this LLVM objdump does not expose Mach-O bind info for this image")


def print_global_slot_reference_scan(image: Path, objdump: str, page: str,
                                    slot_offset: str, label: str,
                                    limit: int = 40) -> list[str]:
    """Find ADRP + nearby load/store references to one exact global data slot."""
    process = subprocess.Popen(
        [objdump, "--macho", "--disassemble", str(image)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    assert process.stdout is not None
    instruction_lines, hits = find_global_slot_references(
        (raw.decode("utf-8", errors="replace").rstrip("\r\n")
         for raw in process.stdout), page, slot_offset
    )
    return_code = process.wait()
    if return_code:
        raise RuntimeError(f"llvm-objdump global-slot scan exited {return_code}")
    print(f"\n[{label}] exact global-slot references")
    reads, writes, other = summarize_global_slot_hits(hits)
    print(f"  slot: {page}+{slot_offset}; instruction_lines={instruction_lines}; "
          f"matches={len(hits)}; reads={reads}; writes={writes}; other={other}")
    for address, instruction in hits[:limit]:
        print(f"  {address}: {instruction}")
    if len(hits) > limit:
        print(f"  ... {len(hits) - limit} additional matches omitted")
    if instruction_lines == 0:
        print("  WARNING: no disassembly instruction lines recognized; scan is inconclusive")
    return [address for address, _ in hits[:limit]]

def print_selector_reference_xrefs(image: Path, objdump: str) -> None:
    """Scan selector-reference slots in one objdump pass and disassemble their first callers."""
    offsets = ["0x4c8", "0x4d0", "0x4d8"]
    process = subprocess.Popen(
        [objdump, "--macho", "--disassemble", str(image)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    assert process.stdout is not None
    instruction_lines, hits = find_global_slot_references_many(
        (raw.decode("utf-8", errors="replace").rstrip("\r\n")
         for raw in process.stdout), "d607000", offsets
    )
    return_code = process.wait()
    if return_code:
        raise RuntimeError(f"llvm-objdump selector-reference scan exited {return_code}")
    selected_addresses: list[str] = []
    print("\n[ChatGPT.framework selector-reference xrefs]")
    print(f"  scanned_instruction_lines={instruction_lines}")
    for offset in offsets:
        rows = hits[offset]
        reads, writes, other = summarize_global_slot_hits(rows)
        print(f"  slot=0xd607000+{offset}; matches={len(rows)}; "
              f"reads={reads}; writes={writes}; other={other}")
        for address, instruction in rows[:24]:
            print(f"    {address}: {instruction}")
        # Keep full disassembly bounded: two representative callers per selector
        # are enough for the next manual register/data-flow pass.
        for address, _ in rows[:2]:
            if address not in selected_addresses:
                selected_addresses.append(address)
        if len(rows) > 24:
            print(f"    ... {len(rows) - 24} additional matches omitted")
    if selected_addresses:
        print_disassembly_summary(
            image, selected_addresses, objdump,
            "ChatGPT.framework selector-reference caller functions",
        )
    if instruction_lines == 0:
        print("  WARNING: no disassembly instruction lines recognized; scan is inconclusive")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ipa", required=True, type=Path)
    args = parser.parse_args()
    if not args.ipa.is_file():
        raise SystemExit("IPA file is missing")
    objdump = find_objdump()

    with tempfile.TemporaryDirectory(prefix="chatgpt-release-audit-") as temp:
        work = Path(temp)
        extracted = {}
        with zipfile.ZipFile(args.ipa) as archive:
            names = set(archive.namelist())
            for label, member in TARGETS.items():
                if member not in names:
                    raise RuntimeError(f"required Mach-O image missing from IPA: {member}")
                destination = work / label
                destination.write_bytes(archive.read(member))
                extracted[label] = destination

        # Re-run the complete metadata inventory but print only compact counts.
        metadata_json = work / "startup-metadata.json"
        command([
            sys.executable, str(ROOT / "scripts" / "audit_startup_metadata.py"),
            str(args.ipa), "--all-binaries", "--json", str(metadata_json),
        ])
        metadata = json.loads(metadata_json.read_text(encoding="utf-8"))
        print("[IPA] startup metadata inventory")
        for binary in metadata.get("binaries", []):
            if binary.get("path") not in (
                "Payload/ChatGPT.app/ChatGPT",
                TARGETS["core"], TARGETS["platform"],
            ):
                continue
            init_count = sum(section.get("entry_count", 0)
                             for section in binary.get("initializer_sections", []))
            nonlazy = next((section.get("pointer_slots") for section in
                            binary.get("metadata_sections", [])
                            if section.get("name") == "__objc_nlclslist"), None)
            print(f"  {binary['path']}: initializer_entries={init_count}; "
                  f"nonlazy_class_slots={nonlazy if nonlazy is not None else 'absent'}")

        # Objective-C audit: only class names and implementation addresses are emitted.
        print("\n[Objective-C] non-lazy +load classes")
        for label in ("core", "platform"):
            output = command([
                sys.executable, str(ROOT / "scripts" / "audit_objc_load_methods.py"),
                str(extracted[label]), "--objdump", objdump,
            ])
            for line in output.splitlines():
                if line.startswith("Non-lazy +load methods:") or re.match(r"0x[0-9a-fA-F]+\s", line):
                    print(f"  {label}: {line.strip()}")

        print_disassembly_summary(extracted["core"], CORE_TARGETS, objdump, "ChatGPT.framework")
        print_disassembly_summary(extracted["platform"], PLATFORM_TARGETS, objdump, "OpenAIXPlat")

        # Search full disassembly internally, but emit only selected offset references.
        print_offset_reference_scan(extracted["platform"], objdump, "OpenAIXPlat",
                                    ("0xe20", "0xe38"))
        print_offset_reference_scan(extracted["core"], objdump, "ChatGPT.framework",
                                    ("0x470",))
        # ODC +load reads a global function-pointer slot at 0xd3ba470.
        odc_slot_sites = print_global_slot_reference_scan(
            extracted["core"], objdump, "d3ba000", "0x470", "ChatGPT.framework"
        )
        if odc_slot_sites:
            print_disassembly_summary(
                extracted["core"], odc_slot_sites[:24], objdump,
                "ChatGPT.framework ODC global-slot callers",
            )
        slot_location = inspect_vm_address(extracted["core"], 0xd3ba470)
        print("\n[ChatGPT.framework ODC global-slot storage]")
        print("  " + json.dumps(slot_location, sort_keys=True))
        print_bind_info_for_slot(extracted["core"], objdump, slot_location)
        try:
            chained = inspect_chained_fixup(extracted["core"], 0xd3ba470)
            print("\\n[dyld chained fixup] ODC GOT slot")
            print("  " + json.dumps(chained, sort_keys=True))
        except (RuntimeError, struct.error, zlib.error) as error:
            print(f"\\n[dyld chained fixup] decode failed: {error}")

        # Run #45: the ODC helpers are dyld stubs. Resolve the GOT slots
        # used by those stubs (0x428 and the adjacent 0x528..0x550 family)
        # instead of treating the stub instructions as the implementation.
        print("\\n[dyld chained fixups] ODC helper-stub GOT slots")
        for slot_address in (0xd3ba428, 0xd3ba528, 0xd3ba530, 0xd3ba538,
                             0xd3ba540, 0xd3ba548, 0xd3ba550, 0xd3ba558):
            try:
                location = inspect_vm_address(extracted["core"], slot_address)
                chained = inspect_chained_fixup(extracted["core"], slot_address)
                print("  " + json.dumps({
                    "slot": hex(slot_address),
                    "section": location.get("section"),
                    "segment": location.get("segment"),
                    "mapped": location.get("mapped"),
                    "fixup": chained,
                }, sort_keys=True))
            except (RuntimeError, struct.error, zlib.error) as error:
                print("  " + json.dumps({"slot": hex(slot_address),
                                         "error": str(error)}, sort_keys=True))

        # Run #46: ODC helper stubs load selector references before tail-calling objc_msgSend.
        # Record storage mapping and raw pointer words; encoded fixups are not ordinary addresses.
        print("\\n[ChatGPT.framework ODC objc selector-reference storage]")
        for selector_ref in (0xd6074c8, 0xd6074d0, 0xd6074d8):
            try:
                location = inspect_vm_address(extracted["core"], selector_ref)
                fixup = inspect_chained_fixup(extracted["core"], selector_ref)
                pointer = int(location["raw_u64"], 16) if location.get("raw_u64") else None
                target = fixup.get("rebase_target_vm_address")
                target_address = int(target, 16) if target else pointer
                selector = (inspect_vm_cstring(extracted["core"], target_address)
                            if target_address is not None else {"mapped": False})
                print("  " + json.dumps({
                    "address": hex(selector_ref),
                    "mapped": location.get("mapped"),
                    "segment": location.get("segment"),
                    "section": location.get("section"),
                    "file_offset": location.get("file_offset"),
                    "raw_u64": location.get("raw_u64"),
                    "chained_fixup": fixup,
                    "selector_vm_address": hex(target_address) if target_address is not None else None,
                    "selector": selector,
                }, sort_keys=True))
            except (RuntimeError, struct.error) as error:
                print("  " + json.dumps({"address": hex(selector_ref), "error": str(error)}, sort_keys=True))
        print_selector_reference_xrefs(extracted["core"], objdump)

        # Expand full containing functions for Valdi globals; short summaries
        # were insufficient to establish whether these paths initialize slots.
        print_disassembly_summary(
            extracted["platform"], ["0x1e24dc", "0x1e26a8"], objdump,
            "OpenAIXPlat Valdi global initializers",
        )

        # Only report the presence of compatibility-sensitive imports, not full symbol tables.
        print("\n[dyld] selected compatibility-sensitive linked frameworks")
        interesting = ("AppIntents", "ActivityKit", "Observation", "FinanceKit", "MarketplaceKit")
        for label, image in (("core", extracted["core"]), ("platform", extracted["platform"])):
            output = command([objdump, "--macho", "--dylibs-used", str(image)])
            matches = sorted({name for name in interesting if name in output})
            print(f"  {label}: {', '.join(matches) if matches else 'none detected'}")

    print("\n[privacy] temporary IPA and extracted Mach-O images removed; no binary artifact uploaded")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, zipfile.BadZipFile, json.JSONDecodeError,
            subprocess.TimeoutExpired) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
