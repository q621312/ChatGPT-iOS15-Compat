#!/usr/bin/env python3
"""Extract complete disassembly for a small, explicitly selected function set."""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

try:
    from .audit_bind_xrefs import parse_function_starts
    from .audit_direct_callers import ADDRESS_RE, RAW_WORDS_RE, extract_target_addresses
except ImportError:
    from audit_bind_xrefs import parse_function_starts
    from audit_direct_callers import ADDRESS_RE, RAW_WORDS_RE, extract_target_addresses


def extract_selected_functions(lines, function_starts, targets):
    starts = sorted(function_starts)
    wanted = set(targets)
    index = -1
    current = None
    rows = {target: [] for target in wanted}
    for line in lines:
        match = ADDRESS_RE.match(line)
        if not match:
            continue
        address = int(match.group(1), 16)
        while index + 1 < len(starts) and starts[index + 1] <= address:
            index += 1
        next_function = starts[index] if index >= 0 else None
        current = next_function
        if current not in wanted:
            continue
        assembly = RAW_WORDS_RE.sub("", match.group(2).replace("\\t", " ").strip()).strip()
        rows[current].append({"address": hex(address), "assembly": assembly})
    return {
        "selected_function_count": len(wanted),
        "functions": [
            {"function_address": hex(target), "instruction_count": len(rows[target]),
             "instructions": rows[target]}
            for target in sorted(wanted)
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("macho", type=Path)
    parser.add_argument("--targets-json", type=Path, required=True)
    parser.add_argument("--objdump", default="llvm-objdump")
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    raw = args.macho.read_bytes()
    targets = extract_target_addresses(json.loads(args.targets_json.read_text(encoding="utf-8")))
    process = subprocess.Popen(
        [args.objdump, "--macho", "--disassemble", "--no-show-raw-insn", str(args.macho)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    assert process.stdout is not None
    result = extract_selected_functions(
        (line.decode("utf-8", "replace").rstrip("\\r\\n") for line in process.stdout),
        parse_function_starts(raw), targets,
    )
    code = process.wait()
    if code:
        raise SystemExit(f"llvm-objdump exited with status {code}")
    args.json.write_text(json.dumps(result, indent=2) + "\\n", encoding="utf-8")
    print(f"Extracted {result['selected_function_count']} selected functions")
    for row in result["functions"]:
        print(f"{row['function_address']}: {row['instruction_count']} instructions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
