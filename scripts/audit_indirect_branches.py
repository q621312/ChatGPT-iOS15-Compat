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
    """Classify helpers and trace object-field loads/stores within the current function."""
    for row in reversed(preceding_instructions):
        assembly = row["assembly"]
        if "literal pool symbol address:" in assembly and re.search(
            r"\bldr\s+" + re.escape(register) + r"\s*,", assembly
        ):
            symbol = assembly.split("literal pool symbol address:", 1)[1].strip()
            if symbol:
                classification = (
                    "compiler_stack_check"
                    if symbol == "___chkstk_darwin"
                    else "literal_pool_symbol"
                )
                return {"classification": classification, "symbol": symbol}

        load = re.match(
            r"^(ldr|ldp)\s+"
            + re.escape(register)
            + r"(?:\s*,\s*(x[0-9]+))?\s*,\s*"
            r"\[\s*(x[0-9]+)(?:\s*,\s*#?([^\]]+))?\s*\]",
            assembly,
            re.IGNORECASE,
        )
        if load:
            mnemonic, second_dest, base, offset = load.groups()
            paired = second_dest.lower() if second_dest else None
            # Only the branch register carries the indirect target; the
            # paired LDP destination is context/data, not the call target.
            loaded_registers = {register}
            stores = []
            load_index = preceding_instructions.index(row)
            store_re = re.compile(
                r"^(str|stp|stur)\s+(x[0-9]+)(?:\s*,\s*(x[0-9]+))?\s*,\s*"
                r"\[\s*(x[0-9]+)(?:\s*,\s*#?([^\]]+))?\s*\]",
                re.IGNORECASE,
            )
            for candidate in preceding_instructions[load_index + 1:]:
                store = store_re.match(candidate["assembly"])
                if not store:
                    continue
                store_mnemonic, source1, source2, dest_base, dest_offset = store.groups()
                sources = [source1.lower()]
                if source2:
                    sources.append(source2.lower())
                matched = [source for source in sources if source in loaded_registers]
                if matched:
                    stores.append({
                        "instruction": candidate["address"],
                        "mnemonic": store_mnemonic.lower(),
                        "stored_registers": matched,
                        "destination_base_register": dest_base.lower(),
                        "destination_offset": (dest_offset or "0").strip(),
                    })
            return {
                "classification": "object_field_load",
                "symbol": None,
                "load_instruction": row["address"],
                "load_mnemonic": mnemonic.lower(),
                "base_register": base.lower(),
                "field_offset": (offset or "0").strip(),
                "paired_destination": paired,
                "function_scope_stores": stores,
            }

        # Stop at a possible redefinition; never attribute an older load
        # through an intervening write to the branch register.
        writes = re.match(
            r"^(?:mov|movz|movn|movk|adr|adrp|add|sub|mul|lsl|lsr|asr|"
            r"csel|csinc|csinv|csneg|ldr|ldrb|ldrh|ldrsw|ldur|ldp|"
            r"ldaxr|ldar|ldxr|fmov)\s+([^,]+)",
            assembly,
            re.IGNORECASE,
        )
        if writes and writes.group(1).strip().lower() == register:
            break

    return {"classification": "unresolved_indirect_target", "symbol": None}

def scan_indirect_branches(lines, function_starts, targets):
    targets = set(targets)
    starts = sorted(function_starts)
    index = -1
    current_function = None
    recent = deque(maxlen=8)
    selected_function_instructions = []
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
            selected_function_instructions = []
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
                classification = classify_indirect_site(
                    register.lower(), selected_function_instructions
                )
                selected[current_function].append({
                    "instruction": hex(address),
                    "mnemonic": mnemonic,
                    "register": register.lower(),
                    "preceding_instructions": preceding,
                    **classification,
                })
        instruction_row = {"address": hex(address), "assembly": assembly}
        recent.append(instruction_row)
        if current_function in selected:
            selected_function_instructions.append(instruction_row)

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
