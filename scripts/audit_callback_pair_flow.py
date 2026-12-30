#!/usr/bin/env python3
"""Correlate Swift-style function/context pointer pairs across selected functions."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

PAIR_RE = re.compile(
    r"^(stp|ldp)\s+(x[0-9]+)\s*,\s*(x[0-9]+)\s*,\s*"
    r"\[\s*(x[0-9]+|sp)(?:\s*,\s*#?([^\]]+))?\s*\]$",
    re.IGNORECASE,
)
BLR_RE = re.compile(r"^blr\s+(x[0-9]+)\s*$", re.IGNORECASE)


BASE_WRITE_RE = re.compile(
    r"^(?P<mnemonic>mov|movz|movn|movk|adr|adrp|add|adds|sub|subs|orr|eor|and|ands|"
    r"lsl|lsr|asr|ubfx|sbfx|sxtw|uxtw|ldr|ldur|ldrb|ldrh|ldrsb|ldrsh|"
    r"ldrsw|ldp|ldnp|csel|csinc|csinv|csneg|cset|madd|msub|mul|mneg)\s+"
    r"(?P<operands>.+)$", re.IGNORECASE
)
REGISTER_RE = re.compile(r"\b([xw][0-9]+)\b", re.IGNORECASE)

def written_registers(assembly):
    """Return canonical X-registers written by a supported instruction form."""
    match = BASE_WRITE_RE.match(assembly.strip())
    if not match:
        return set()
    mnemonic = match.group("mnemonic").lower()
    operands = match.group("operands")
    if mnemonic in {"ldp", "ldnp"}:
        pair_destinations = re.match(
            r"^\s*([xw][0-9]+)\s*,\s*([xw][0-9]+)",
            operands,
            re.IGNORECASE,
        )
        destinations = list(pair_destinations.groups()) if pair_destinations else []
    else:
        destinations = REGISTER_RE.findall(operands.split(",", 1)[0])
    return {
        ("x" + reg[1:] if reg.startswith("w") else reg)
        for reg in (item.lower() for item in destinations)
    }


def classify_base_origin(instructions, before_index, base_register):
    """Report the last visible same-function write to a pair's base register.

    An inherited register is only an entry-value observation; it does not prove
    that different functions receive the same object instance.
    """
    canonical = base_register.lower()
    last_write = None
    for row in instructions[:before_index]:
        assembly = row.get("assembly", "").strip()
        match = BASE_WRITE_RE.match(assembly)
        if not match:
            continue
        mnemonic = match.group("mnemonic").lower()
        operands = match.group("operands")
        # Loads and arithmetic instructions write their first destination;
        # pair loads write both destination registers. Stores are excluded.
        if mnemonic in {"ldp", "ldnp"}:
            pair_destinations = re.match(
                r"^\s*([xw][0-9]+)\s*,\s*([xw][0-9]+)",
                operands,
                re.IGNORECASE,
            )
            destinations = list(pair_destinations.groups()) if pair_destinations else []
        else:
            first_operand = operands.split(",", 1)[0]
            destinations = REGISTER_RE.findall(first_operand)
        normalized = {
            ("x" + reg[1:] if reg.startswith("w") else reg)
            for reg in (item.lower() for item in destinations)
        }
        if canonical in normalized:
            last_write = {"instruction": row.get("address"), "assembly": assembly}
    if last_write:
        return {"classification": "same_function_write", **last_write}
    return {"classification": "inherited_at_function_entry", "instruction": None, "assembly": None}

def classify_register_entry_preservation(instructions, before_index, register):
    """Describe ARM64 callee-saved status and visible stack preservation.

    This is ABI evidence only: a saved x19-x28 value is not proof of object
    identity, nor does it identify the runtime's async-context convention.
    """
    canonical = register.lower()
    try:
        number = int(canonical[1:])
    except (ValueError, IndexError):
        number = -1
    abi_class = "arm64_callee_saved" if canonical.startswith("x") and 19 <= number <= 28 else "not_arm64_callee_saved"
    saved = None
    for row in instructions[:before_index]:
        assembly = row.get("assembly", "").strip()
        match = PAIR_RE.match(assembly)
        if match:
            mnemonic, first, second, base, _offset = match.groups()
            if mnemonic.lower() in {"stp"} and base.lower() == "sp" and canonical in {first.lower(), second.lower()}:
                saved = {"instruction": row.get("address"), "assembly": assembly}
        else:
            stack_store = re.match(r"^(?:str|stur)\s+([xw][0-9]+)\s*,\s*\[\s*sp(?:\s*,|\s*\])", assembly, re.IGNORECASE)
            if stack_store and stack_store.group(1).lower() == canonical:
                saved = {"instruction": row.get("address"), "assembly": assembly}
    return {
        "abi_classification": abi_class,
        "saved_to_stack_before_observation": saved is not None,
        "stack_save": saved,
    }


def nearby_branch_evidence(instructions, index, before=6, after=2):
    """Capture nearby conditional branches without claiming CFG reachability."""
    conditional = re.compile(
        r"^(?P<mnemonic>b\.(?:eq|ne|lt|le|gt|ge|hi|hs|lo|ls|mi|pl|vs|vc)|"
        r"cbz|cbnz|tbz|tbnz)\s+(?P<operands>.+)$",
        re.IGNORECASE,
    )
    prior = []
    for row in instructions[max(0, index - before):index]:
        assembly = row.get("assembly", "").strip()
        if conditional.match(assembly):
            prior.append({"instruction": row.get("address"), "assembly": assembly})
    following = []
    for row in instructions[index + 1:index + 1 + after]:
        assembly = row.get("assembly", "").strip()
        if conditional.match(assembly):
            following.append({"instruction": row.get("address"), "assembly": assembly})
    address_to_index = {
        str(row.get("address", "")).lower(): position
        for position, row in enumerate(instructions)
    }
    for branch in prior + following:
        operands = branch["assembly"].split(None, 1)[1] if " " in branch["assembly"] else ""
        targets = re.findall(r"0x[0-9a-f]+", operands, re.IGNORECASE)
        target = targets[-1].lower() if targets else None
        target_index = address_to_index.get(target) if target else None
        branch["branch_target"] = target
        branch["branch_target_index"] = target_index
        branch["target_relation_to_call"] = (
            "target_before_call" if target_index is not None and target_index < index
            else "target_at_or_after_call" if target_index is not None and target_index >= index
            else "target_not_resolved_in_function_window"
        )
    return {
        "preceding_conditional_branches": prior,
        "following_conditional_branches": following,
        "classification": "nearby_branch_target_indexed_not_full_cfg_proof",
    }


def analyze_callback_pairs(data):
    observations = []
    for function in data.get("functions", []):
        instructions = function.get("instructions", [])
        for index, row in enumerate(instructions):
            match = PAIR_RE.match(row.get("assembly", "").strip())
            if not match:
                continue
            mnemonic, first, second, base, offset = match.groups()
            first, second, base = first.lower(), second.lower(), base.lower()
            # Stack-frame spills are ABI preservation, not object-field pairs.
            if base == "sp":
                continue
            next_calls = []
            for candidate in instructions[index + 1:index + 3]:
                candidate_assembly = candidate.get("assembly", "").strip()
                branch = BLR_RE.match(candidate_assembly)
                if branch and branch.group(1).lower() == first:
                    next_calls.append(candidate.get("address"))
                    break
                # Do not attribute a later BLR to this loaded callback if the
                # callback register was overwritten in between.
                if first in written_registers(candidate_assembly):
                    break
            observations.append({
                "function_address": function.get("function_address"),
                "instruction": row.get("address"),
                "operation": "store" if mnemonic.lower() == "stp" else "load",
                "register_pair": [first, second],
                "base_register": base,
                "field_offset": (offset or "0").strip().lower(),
                "base_origin": classify_base_origin(instructions, index, base),
                "base_register_abi": classify_register_entry_preservation(instructions, index, base),
                "followed_by_indirect_call": bool(next_calls),
                "indirect_call_instruction": next_calls[0] if next_calls else None,
            })

    groups = {}
    for row in observations:
        key = (
            row["base_register"], row["field_offset"],
            tuple(row["register_pair"]),
        )
        groups.setdefault(key, []).append(row)

    correlations = []
    for (base, offset, registers), rows in sorted(groups.items()):
        stores = [r for r in rows if r["operation"] == "store"]
        loads = [r for r in rows if r["operation"] == "load"]
        if stores and loads:
            correlations.append({
                "base_register": base,
                "field_offset": offset,
                "register_pair": list(registers),
                "stores": stores,
                "loads": loads,
                "store_function_count": len({r["function_address"] for r in stores}),
                "load_function_count": len({r["function_address"] for r in loads}),
            })
    # A register-agnostic layout pass is intentionally weaker than the strict
    # correlation above: register allocation may differ between functions.
    # Matching offsets and pair widths only nominate shared-layout candidates;
    # it does not prove a shared object, field type, or callback identity.
    layout_groups = {}
    for row in observations:
        key = (row["field_offset"], len(row["register_pair"]))
        layout_groups.setdefault(key, []).append(row)

    layout_candidates = []
    for (offset, pair_width), rows in sorted(layout_groups.items()):
        stores = [row for row in rows if row["operation"] == "store"]
        loads = [row for row in rows if row["operation"] == "load"]
        store_functions = sorted({row["function_address"] for row in stores})
        load_functions = sorted({row["function_address"] for row in loads})
        if stores and loads and set(store_functions) != set(load_functions):
            layout_candidates.append({
                "field_offset": offset,
                "register_pair_width": pair_width,
                "stores": stores,
                "loads": loads,
                "store_function_addresses": store_functions,
                "load_function_addresses": load_functions,
                "classification": "offset_only_layout_candidate_not_identity",
                "limitations": [
                    "register_names_may_differ_due_to_register_allocation",
                    "same_offset_does_not_prove_same_object_layout",
                    "same_pair_width_does_not_prove_callback_context_semantics",
                ],
            })

    # Detect concrete callback-pair relay and dispatch shapes. A relay is
    # LDP pair -> STP same pair -> BLR first register; a dispatch is
    # LDP pair -> BLR first register. These shapes do not prove object identity.
    relay_sequences = []
    dispatch_sequences = []
    for function in data.get("functions", []):
        instructions = function.get("instructions", [])
        for index, row in enumerate(instructions):
            match = PAIR_RE.match(row.get("assembly", "").strip())
            if not match or match.group(1).lower() != "ldp":
                continue
            _mn, first, second, base, source_offset = match.groups()
            first, second, base = first.lower(), second.lower(), base.lower()
            if index + 1 < len(instructions):
                store = PAIR_RE.match(instructions[index + 1].get("assembly", "").strip())
                if store and store.group(1).lower() == "stp":
                    _smn, sf, ss, sb, destination_offset = store.groups()
                    if (sf.lower(), ss.lower(), sb.lower()) == (first, second, base):
                        if index + 2 < len(instructions):
                            call = BLR_RE.match(instructions[index + 2].get("assembly", "").strip())
                            if call and call.group(1).lower() == first:
                                relay_sequences.append({
                                    "function_address": function.get("function_address"),
                                    "load_instruction": row.get("address"),
                                    "store_instruction": instructions[index + 1].get("address"),
                                    "call_instruction": instructions[index + 2].get("address"),
                                    "base_register": base,
                                    "register_pair": [first, second],
                                    "source_offset": (source_offset or "0").strip().lower(),
                                    "destination_offset": (destination_offset or "0").strip().lower(),
                                    "classification": "load_store_then_indirect_call_candidate",
                                    "branch_evidence": nearby_branch_evidence(instructions, index + 2),
                                })
            if index + 1 < len(instructions):
                call = BLR_RE.match(instructions[index + 1].get("assembly", "").strip())
                if call and call.group(1).lower() == first:
                    dispatch_sequences.append({
                        "function_address": function.get("function_address"),
                        "load_instruction": row.get("address"),
                        "call_instruction": instructions[index + 1].get("address"),
                        "base_register": base,
                        "register_pair": [first, second],
                        "field_offset": (source_offset or "0").strip().lower(),
                        "classification": "field_pair_load_then_indirect_call_candidate",
                        "branch_evidence": nearby_branch_evidence(instructions, index + 1),
                    })

    relay_matches = []
    for relay in relay_sequences:
        for dispatch in dispatch_sequences:
            if relay["destination_offset"] == dispatch["field_offset"]:
                relay_matches.append({
                    "producer_function": relay["function_address"],
                    "consumer_function": dispatch["function_address"],
                    "field_offset": relay["destination_offset"],
                    "producer_load_instruction": relay["load_instruction"],
                    "producer_store_instruction": relay["store_instruction"],
                    "producer_call_instruction": relay["call_instruction"],
                    "consumer_load_instruction": dispatch["load_instruction"],
                    "consumer_call_instruction": dispatch["call_instruction"],
                    "classification": "matching_callback_pair_relay_and_dispatch_shape_not_object_identity",
                    "limitations": [
                        "same_field_offset_does_not_prove_same_object_instance",
                        "pair_second_register_semantics_are_unknown",
                        "indirect_call_target_is_not_resolved_by_this_pattern",
                    ],
                })

    return {
        "function_count": len(data.get("functions", [])),
        "pair_observation_count": len(observations),
        "callback_pair_relay_sequence_count": len(relay_sequences),
        "callback_pair_dispatch_sequence_count": len(dispatch_sequences),
        "cross_function_relay_match_count": len(relay_matches),
        "callback_pair_relay_sequences": relay_sequences,
        "callback_pair_dispatch_sequences": dispatch_sequences,
        "cross_function_relay_matches": relay_matches,
        "cross_function_pair_count": len(correlations),
        "offset_layout_candidate_count": len(layout_candidates),
        "observations": observations,
        "cross_function_correlations": correlations,
        "offset_layout_candidates": layout_candidates,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    result = analyze_callback_pairs(data)
    args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Pair observations: {result['pair_observation_count']}")
    print(f"Cross-function pair correlations: {result['cross_function_pair_count']}")
    for row in result["cross_function_correlations"]:
        print(f"{row['base_register']}+{row['field_offset']} "
              f"pair={','.join(row['register_pair'])} "
              f"stores={len(row['stores'])} loads={len(row['loads'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
