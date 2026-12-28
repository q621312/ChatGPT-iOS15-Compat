#!/usr/bin/env python3
"""Inventory AArch64 indirect branch sites inside selected functions.

The report captures a short instruction window before each site. It does not
resolve the branch register's runtime value or prove a call target.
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

INDIRECT_RE = re.compile(
    r"^(blr|br|blraa|blrab|blraaz|blrabz|braa|brab|braaz|brabz)\s+"
    r"(x[0-9]+|xzr)(?:,|\s|$)",
    re.IGNORECASE,
)
CALL_MNEMONICS = {"blr", "blraa", "blrab", "blraaz", "blrabz"}
JUMP_MNEMONICS = {"br", "braa", "brab", "braaz", "brabz"}
ALL_MNEMONICS = CALL_MNEMONICS | JUMP_MNEMONICS


def classify_indirect_site(register, preceding_instructions):
    """Classify only directly evidenced literal-pool helper targets."""
    for row in reversed(preceding_instructions):
        assembly = row["assembly"]
        if "literal pool symbol address:" not in assembly:
            continue
        if not re.search(r"\\bldr\\s+" + re.escape(register) + r"\\s*,", assembly):
            continue
        symbol = assembly.split("literal pool symbol address:", 1)[1].strip()
        if symbol:
            classification = (
                "compiler_stack_check"
                if symbol == "___chkstk_darwin"
                else "literal_pool_symbol"
            )
            return {"classification": classification, "symbol": symbol}
    return {"classification": "unresolved_indirect_target", "symbol": None}


def scan_indirect_branches(lines, function_starts, targets):
    targets = set(targets)
    starts = sorted(function_starts)
    index = -1
    current_function = None
    recent = deque(maxlen=8)
    instruction_count = 0
    indirect_counts = {name: 0 for name in ALL_MNEMONICS}
    selected = {target: [] for target in targets}
    selected_counts = {
        target: {name: 0 for name in ALL_MNEMONICS} for target in targets
    }

    for line in lines:
        match = ADDRESS_RE.match(line)
        if not match:
            continue
        instruction_count += 1
        address = int(match.group(1), 16)
        while index + 1 < len(starts) and starts[index + 1] <= address:
            index += 1
        next_function = starts[index] if index >= 0 else None
        if next_function != current_function:
            recent.clear()
        current_function = next_function

        assembly = match.group(2).replace("\t", " ").strip()
        assembly = RAW_WORDS_RE.sub("", assembly).strip()
        branch = INDIRECT_RE.match(assembly)
        if branch:
            mnemonic, register = branch.groups()
            mnemonic = mnemonic.lower()
            indirect_counts[mnemonic] += 1
            if current_function in selected:
                selected_counts[current_function][mnemonic] += 1
                preceding = list(recent)
                classification = classify_indirect_site(register.lower(), preceding)
                selected[current_function].append({
                    "instruction": hex(address),
                    "mnemonic": mnemonic,
                    "register": register.lower(),
                    "preceding_instructions": preceding,
                    **classification,
                })
        recent.append({"address": hex(address), "assembly": assembly})

    rows = []
    for target in sorted(targets):
        sites = selected[target]
        counts = selected_counts[target]
        rows.append({
            "function_address": hex(target),
            "blr_count": sum(counts[name] for name in CALL_MNEMONICS),
            "br_count": sum(counts[name] for name in JUMP_MNEMONICS),
            "indirect_branch_count": len(sites),
            "mnemonic_counts": counts,
            "sites": sites,
        })
    return {
        "instruction_count": instruction_count,
        "blr_count": sum(indirect_counts[name] for name in CALL_MNEMONICS),
        "br_count": sum(indirect_counts[name] for name in JUMP_MNEMONICS),
        "indirect_branch_count": sum(indirect_counts.values()),
        "mnemonic_counts": indirect_counts,
        "target_function_count": len(targets),
        "targets_with_indirect_branches": sum(
            bool(row["indirect_branch_count"]) for row in rows
        ),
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
    targets = extract_target_addresses(
        json.loads(args.targets_json.read_text(encoding="utf-8"))
    )
    process = subprocess.Popen(
        [args.objdump, "--macho", "--disassemble", "--no-show-raw-insn", str(args.macho)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    assert process.stdout is not None
    result = scan_indirect_branches(
        (line.decode("utf-8", "replace").rstrip("\r\n") for line in process.stdout),
        parse_function_starts(raw),
        targets,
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
