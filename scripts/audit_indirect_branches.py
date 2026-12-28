#!/usr/bin/env python3
"""Report BLR/BR indirect-branch sites inside selected AArch64 functions.

This is a function-local dispatch inventory. It does not resolve register
values or prove that an indirect branch targets a particular API function.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import deque
from pathlib import Path

try:
    from .audit_bind_xrefs import parse_function_starts
    from .audit_direct_callers import ADDRESS_RE, RAW_WORDS_RE, extract_target_addresses
except ImportError:
    from audit_bind_xrefs import parse_function_starts
    from audit_direct_callers import ADDRESS_RE, RAW_WORDS_RE, extract_target_addresses

INDIRECT_RE = re.compile(r"^(blr|br|blraa|blrab|blraaz|blrabz|braa|brab|braaz|brabz)\s+(x[0-9]+|xzr)(?:,|\s|$)", re.IGNORECASE)


def scan_indirect_branches(lines, function_starts, targets):
    targets = set(targets)
    starts = sorted(function_starts)
    index = -1
    current_function = None
    recent = deque(maxlen=8)
    instruction_count = 0
    indirect_counts = {"blr": 0, "br": 0, "blraa": 0, "blrab": 0, "blraaz": 0, "blrabz": 0, "braa": 0, "brab": 0, "braaz": 0, "brabz": 0}
    selected = {target: [] for target in targets}
    selected_counts = {target: dict.fromkeys(indirect_counts, 0) for target in targets}

    for line in lines:
        match = ADDRESS_RE.match(line)
        if not match:
            continue
        instruction_count += 1
        address = int(match.group(1), 16)
        while index + 1 < len(starts) and starts[index + 1] <= address:
            index += 1
        current_function = starts[index] if index >= 0 else None
        assembly = match.group(2).replace("\t", " ").strip()
        assembly = RAW_WORDS_RE.sub("", assembly).strip()
        branch = INDIRECT_RE.match(assembly)
        if not branch:
            continue
        mnemonic, register = branch.groups()
        mnemonic = mnemonic.lower()
        indirect_counts[mnemonic] += 1
        if current_function in selected:
            selected_counts[current_function][mnemonic] += 1
            selected[current_function].append({
                "instruction": hex(address),
                "mnemonic": mnemonic,
                "register": register.lower(),
                "preceding_instructions": list(recent),
            })
        recent.append({"address": hex(address), "assembly": assembly})

    rows = []
    for target in sorted(targets):
        sites = selected[target]
        counts = selected_counts[target]
        rows.append({
            "function_address": hex(target),
            "blr_count": sum(counts[name] for name in ("blr", "blraa", "blrab", "blraaz", "blrabz")),
            "br_count": sum(counts[name] for name in ("br", "braa", "brab", "braaz", "brabz")),
            "indirect_branch_count": len(sites),
            "mnemonic_counts": counts,
            "sites": sites,
        })
    return {
        "instruction_count": instruction_count,
        "blr_count": sum(indirect_counts[name] for name in ("blr", "blraa", "blrab", "blraaz", "blrabz")),
        "br_count": sum(indirect_counts[name] for name in ("br", "braa", "brab", "braaz", "brabz")),
        "indirect_branch_count": sum(indirect_counts.values()),
        "mnemonic_counts": indirect_counts,
        "target_function_count": len(targets),
        "targets_with_indirect_branches": sum(bool(row["indirect_branch_count"]) for row in rows),
        "targets": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("macho", type=Path)
    parser.add_argument("--targets-json", type=Path, required=True)
    parser.add_argument("--objdump", default="llvm-objdump")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()

    raw = args.macho.read_bytes()
    targets = extract_target_addresses(json.loads(args.targets_json.read_text(encoding="utf-8")))
    process = subprocess.Popen(
        [args.objdump, "--macho", "--disassemble", "--no-show-raw-insn", str(args.macho)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    assert process.stdout is not None
    result = scan_indirect_branches(
        (line.decode("utf-8", "replace").rstrip("\r\n") for line in process.stdout),
        parse_function_starts(raw), targets
    )
    code = process.wait()
    if code:
        raise SystemExit(f"llvm-objdump exited with status {code}")
    print(json.dumps(result, indent=2))
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
