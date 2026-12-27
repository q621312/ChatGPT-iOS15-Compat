#!/usr/bin/env python3
"""Index direct AArch64 BL callers of functions identified by bind-slot xrefs."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

try:
    from .audit_bind_xrefs import parse_function_starts
except ImportError:
    from audit_bind_xrefs import parse_function_starts

ADDRESS_RE = re.compile(r"^\s*(?:0x)?([0-9a-fA-F]{4,16}):\s*(.*)$")
BL_RE = re.compile(r"^bl\s+(?:0x)?([0-9a-fA-F]{4,16})(?:\s|$)", re.IGNORECASE)
RAW_WORDS_RE = re.compile(r"^(?:(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{4})\s+)+")


def extract_target_addresses(data):
    """Read target addresses from either an xref report or a compact address list."""
    if isinstance(data, dict) and "references_by_function" in data:
        values = [
            row["function_address"]
            for row in data.get("references_by_function", [])
            if row.get("function_address")
        ]
    elif isinstance(data, dict):
        values = data.get("targets", [])
    elif isinstance(data, list):
        values = data
    else:
        raise ValueError("target address input must be an object or list")
    return sorted({int(value, 16) if isinstance(value, str) else int(value)
                   for value in values})


def index_direct_callers(lines, function_starts, targets):
    targets = set(targets)
    callers = {target: set() for target in targets}
    starts = sorted(function_starts)
    index = -1
    current_function = None
    instruction_count = 0
    branch_count = 0
    bl_mnemonic_count = 0
    sample_instructions = []
    for line in lines:
        match = ADDRESS_RE.match(line)
        if not match:
            continue
        instruction_count += 1
        address = int(match.group(1), 16)
        while index + 1 < len(starts) and starts[index + 1] <= address:
            index += 1
        if index >= 0:
            current_function = starts[index]
        assembly = match.group(2).split(";", 1)[0].strip()
        # llvm-objdump may print raw instruction bytes before the mnemonic,
        # with either spaces or tab-separated columns. Strip encoding words
        # without discarding the mnemonic/operand columns.
        assembly = assembly.replace("\t", " ").strip()
        assembly = RAW_WORDS_RE.sub("", assembly).strip()
        if len(sample_instructions) < 12:
            sample_instructions.append({"address": hex(address), "assembly": assembly})
        branch = BL_RE.match(assembly)
        if not branch:
            continue
        bl_mnemonic_count += 1
        if current_function is None:
            continue
        branch_count += 1
        destination = int(branch.group(1), 16)
        if destination in callers:
            callers[destination].add(current_function)
    return {
        "instruction_count": instruction_count,
        "direct_bl_count": branch_count,
        "bl_mnemonic_count": bl_mnemonic_count,
        "unattributed_bl_count": bl_mnemonic_count - branch_count,
        "sample_instructions": sample_instructions,
        "targets": [
            {"target": hex(target), "caller_count": len(callers[target]),
             "callers": [hex(value) for value in sorted(callers[target])]}
            for target in sorted(targets)
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("macho", type=Path)
    target_group = parser.add_mutually_exclusive_group(required=True)
    target_group.add_argument("--targets-json", type=Path,
                              help="JSON output from audit_bind_xrefs.py")
    target_group.add_argument("--target-addresses-json", type=Path,
                              help="JSON object with a 'targets' array of hex function addresses")
    parser.add_argument("--objdump", default="llvm-objdump")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()

    raw = args.macho.read_bytes()
    targets_data = json.loads(args.targets_json.read_text(encoding="utf-8"))
    targets_data = json.loads(
        (args.targets_json or args.target_addresses_json).read_text(encoding="utf-8")
    )
    targets = extract_target_addresses(targets_data)
    starts = parse_function_starts(raw)
    process = subprocess.Popen(
        [args.objdump, "--macho", "--disassemble", "--no-show-raw-insn", str(args.macho)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    assert process.stdout is not None
    result = index_direct_callers(
        (line.decode("utf-8", "replace").rstrip("\r\n")
         for line in process.stdout), starts, targets
    )
    code = process.wait()
    if code:
        raise SystemExit(f"llvm-objdump exited with status {code}")
    result["target_function_count"] = len(targets)
    result["function_start_count"] = len(starts)
    print(json.dumps(result, indent=2))
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
