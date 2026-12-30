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



def build_control_flow_graph(instructions):
    """Build a bounded CFG from direct AArch64 branches in one disassembly window.

    Unknown/out-of-window targets and indirect branches are retained as
    unresolved exits. BL/BLR calls are not terminators: their fallthrough
    continuation remains in the intraprocedural graph.
    """
    if not instructions:
        return {"basic_blocks": [], "edges": [], "reachable_block_indices": [],
                "unresolved_branch_targets": [], "classification": "bounded_cfg_no_instructions"}

    address_to_index = {}
    for index, row in enumerate(instructions):
        try:
            address_to_index[int(str(row.get("address", "")), 16)] = index
        except (TypeError, ValueError):
            continue

    conditional_re = re.compile(
        r"^(?:b\.(?:eq|ne|lt|le|gt|ge|hi|hs|lo|ls|mi|pl|vs|vc|al|nv)|"
        r"cbz|cbnz|tbz|tbnz)\s+(.+)$", re.IGNORECASE)
    unconditional_re = re.compile(r"^b\s+(0x[0-9a-f]+|[0-9a-f]+)\s*$", re.IGNORECASE)
    indirect_re = re.compile(r"^(?:br|braa|brab|braaz|brabz)\s+", re.IGNORECASE)
    leaders = {0}
    parsed = []
    unresolved = []

    for index, row in enumerate(instructions):
        assembly = row.get("assembly", "").split(";", 1)[0].strip()
        lower = assembly.lower()
        conditional = conditional_re.match(lower)
        unconditional = unconditional_re.match(lower)
        branch_target = None
        branch_kind = None
        if conditional:
            branch_kind = "conditional"
            hits = re.findall(r"0x[0-9a-f]+|(?<![a-z0-9])[0-9a-f]+$", conditional.group(1), re.IGNORECASE)
            if hits:
                try:
                    branch_target = int(hits[-1], 16)
                except ValueError:
                    branch_target = None
        elif unconditional:
            branch_kind = "unconditional"
            try:
                branch_target = int(unconditional.group(1), 16)
            except ValueError:
                branch_target = None

        target_index = address_to_index.get(branch_target) if branch_target is not None else None
        if branch_kind and target_index is not None:
            leaders.add(target_index)
        elif branch_kind:
            unresolved.append({"instruction": row.get("address"), "target": hex(branch_target) if branch_target is not None else None,
                               "branch_kind": branch_kind, "reason": "target_not_in_function_window"})
        if branch_kind == "conditional" and index + 1 < len(instructions):
            leaders.add(index + 1)
        if branch_kind == "unconditional" or lower.startswith("ret") or indirect_re.match(lower):
            if index + 1 < len(instructions):
                leaders.add(index + 1)
        parsed.append({"index": index, "assembly": lower, "branch_kind": branch_kind,
                       "target_index": target_index, "target_address": hex(branch_target) if branch_target is not None else None,
                       "indirect_jump": bool(indirect_re.match(lower)),
                       "return": lower.startswith("ret")})

    starts = sorted(leaders)
    blocks = []
    index_to_block = {}
    for block_id, start in enumerate(starts):
        end = (starts[block_id + 1] - 1) if block_id + 1 < len(starts) else len(instructions) - 1
        block = {"block_index": block_id, "start_index": start, "end_index": end,
                 "start_address": instructions[start].get("address"),
                 "end_address": instructions[end].get("address"),
                 "terminator_assembly": parsed[end]["assembly"],
                 "terminator_branch_kind": parsed[end]["branch_kind"],
                 "terminator_target_index": parsed[end]["target_index"]}
        blocks.append(block)
        for instruction_index in range(start, end + 1):
            index_to_block[instruction_index] = block_id

    edges = []
    for block in blocks:
        last = parsed[block["end_index"]]
        source = block["block_index"]
        next_block = source + 1 if source + 1 < len(blocks) else None
        if last["branch_kind"] == "conditional":
            if last["target_index"] is not None:
                edges.append({"from": source, "to": index_to_block[last["target_index"]], "kind": "conditional_taken"})
            if next_block is not None:
                edges.append({"from": source, "to": next_block, "kind": "conditional_fallthrough"})
        elif last["branch_kind"] == "unconditional":
            if last["target_index"] is not None:
                edges.append({"from": source, "to": index_to_block[last["target_index"]], "kind": "unconditional"})
        elif last["return"] or last["indirect_jump"]:
            pass
        elif next_block is not None:
            edges.append({"from": source, "to": next_block, "kind": "fallthrough"})

    reachable = set()
    if blocks:
        pending = [0]
        adjacency = {}
        for edge in edges:
            adjacency.setdefault(edge["from"], []).append(edge["to"])
        while pending:
            current = pending.pop()
            if current in reachable:
                continue
            reachable.add(current)
            pending.extend(adjacency.get(current, []))

    predecessors = {block["block_index"]: set() for block in blocks}
    for edge in edges:
        predecessors[edge["to"]].add(edge["from"])

    # Standard iterative dominator computation over the reachable subgraph.
    reachable_order = sorted(reachable)
    dominators = {}
    for node in reachable_order:
        dominators[node] = {node} if node == 0 else set(reachable)
    changed = True
    while changed:
        changed = False
        for node in reachable_order:
            if node == 0:
                continue
            preds = [p for p in predecessors[node] if p in reachable]
            if not preds:
                new_dom = {node}
            else:
                common = set(dominators[preds[0]])
                for pred in preds[1:]:
                    common.intersection_update(dominators[pred])
                new_dom = common | {node}
            if new_dom != dominators[node]:
                dominators[node] = new_dom
                changed = True

    for block in blocks:
        block_id = block["block_index"]
        block["reachable_from_entry"] = block_id in reachable
        block["successors"] = sorted({edge["to"] for edge in edges if edge["from"] == block_id})
        block["predecessors"] = sorted(predecessors[block_id])
        if block_id in dominators:
            doms = sorted(dominators[block_id])
            strict = [candidate for candidate in doms if candidate != block_id]
            immediate = None
            if strict:
                # The immediate dominator is the strict dominator dominated
                # by every other strict dominator.
                immediate = next((candidate for candidate in strict
                                  if all(other == candidate or other in dominators[candidate]
                                         for other in strict)), None)
            block["dominator_block_indices"] = doms
            block["immediate_dominator"] = immediate
        else:
            block["dominator_block_indices"] = []
            block["immediate_dominator"] = None
    return {
        "basic_blocks": blocks,
        "edges": edges,
        "reachable_block_indices": sorted(reachable),
        "dominator_analysis": "iterative_dominators_over_bounded_reachable_cfg",
        "unresolved_branch_targets": unresolved,
        "classification": "bounded_intraprocedural_cfg_direct_branches_only",
        "limitations": [
            "indirect_branch_targets_are_unresolved",
            "branch_targets_outside_disassembly_window_are_unresolved",
            "call_targets_and_runtime_conditions_are_not_resolved",
            "reachable_means_graph_reachable_not_runtime_executed",
        ],
    }


def trace_branch_condition_sources(instructions, branch_index, max_lookback=256):
    """Trace nearest visible branch-condition producers; not CFG dataflow."""
    assembly = instructions[branch_index].get("assembly", "").strip()
    match = re.match(
        r"^(?P<mnemonic>b\.(?:eq|ne|lt|le|gt|ge|hi|hs|lo|ls|mi|pl|vs|vc)|cbz|cbnz|tbz|tbnz)\s+(?P<operands>.+)$",
        assembly, re.IGNORECASE)
    if not match:
        return {"classification": "unsupported_branch_condition_form", "branch_assembly": assembly}
    mnemonic = match.group("mnemonic").lower()
    registers = []
    if mnemonic.startswith(("cbz", "cbnz", "tbz", "tbnz")):
        first = re.match(r"\s*([xw][0-9]+)", match.group("operands"), re.IGNORECASE)
        if first:
            reg = first.group(1).lower()
            registers.append("x" + reg[1:] if reg.startswith("w") else reg)
    start = max(0, branch_index - max_lookback)
    sources = []
    for register in registers:
        source = None
        for row in reversed(instructions[start:branch_index]):
            candidate = row.get("assembly", "").strip()
            if re.match(r"^(?:bl|blr)\s+", candidate, re.IGNORECASE) and register == "x0":
                source = {"register": register, "instruction": row.get("address"),
                          "assembly": candidate, "source_kind": "call_return_value_x0",
                          "limitation": "callee semantics and runtime return value unknown"}
                break
            if register in written_registers(candidate):
                source = {"register": register, "instruction": row.get("address"),
                          "assembly": candidate,
                          "source_kind": "nearest_visible_same_function_definition"}
                break
        if source is None:
            source = {"register": register, "instruction": None, "assembly": None,
                      "source_kind": "inherited_at_function_entry_or_outside_lookback"}
        sources.append(source)
    flag_source = None
    if mnemonic.startswith("b."):
        for row in reversed(instructions[start:branch_index]):
            candidate = row.get("assembly", "").strip()
            if re.match(r"^(?:cmp|cmn|tst|teq|ccmp|ccmn|adds|subs|ands)\s+", candidate, re.IGNORECASE):
                flag_source = {"instruction": row.get("address"), "assembly": candidate,
                               "source_kind": "nearest_visible_nzcv_producer",
                               "limitation": "prior flag-setting chain and runtime flags not evaluated"}
                break
        if flag_source is None:
            flag_source = {"source_kind": "nzcv_inherited_or_outside_lookback"}
    return {"branch_assembly": assembly, "tested_register_sources": sources,
            "nzcv_source": flag_source,
            "classification": "bounded_linear_nearest_definition_not_cfg_dataflow"}



def trace_branch_condition_sources_cfg(instructions, branch_index, cfg):
    """Trace register/NZCV definitions through a bounded intraprocedural CFG.

    Reaching definitions at joins are retained as sets. Calls conservatively
    clobber caller-saved registers and NZCV; x0 receives a call-return marker.
    No values, branch outcomes, or callee semantics are evaluated.
    """
    branch_asm = instructions[branch_index].get("assembly", "").strip()
    match = re.match(
        r"^(?P<mnemonic>b\\.(?:eq|ne|lt|le|gt|ge|hi|hs|lo|ls|mi|pl|vs|vc)|cbz|cbnz|tbz|tbnz)\\s+(?P<operands>.+)$",
        branch_asm, re.IGNORECASE)
    if not match or not cfg.get("basic_blocks"):
        return {"classification": "branch_not_mapped_or_unsupported", "branch_assembly": branch_asm}
    mnemonic = match.group("mnemonic").lower()
    tested = []
    if mnemonic.startswith(("cbz", "cbnz", "tbz", "tbnz")):
        reg_match = re.match(r"\\s*([xw][0-9]+)", match.group("operands"), re.IGNORECASE)
        if reg_match:
            reg = reg_match.group(1).lower()
            tested.append("x" + reg[1:] if reg.startswith("w") else reg)
    blocks = cfg["basic_blocks"]
    target_block = next((b for b in blocks if b["start_index"] <= branch_index <= b["end_index"]), None)
    if target_block is None:
        return {"classification": "branch_not_mapped_to_cfg", "branch_assembly": branch_asm}
    preds = {b["block_index"]: [] for b in blocks}
    for edge in cfg.get("edges", []):
        preds.setdefault(edge["to"], []).append(edge["from"])
    ins, outs = {b["block_index"]: {} for b in blocks}, {b["block_index"]: {} for b in blocks}
    call_re = re.compile(r"^(?:bl|blr)\\s+", re.IGNORECASE)
    flags_re = re.compile(r"^(?:cmp|cmn|tst|teq|ccmp|ccmn|adds|subs|ands)\\s+", re.IGNORECASE)
    caller_saved = {"x" + str(n) for n in range(19)}

    def merge(states):
        merged = {}
        for state in states:
            for reg, defs in state.items():
                merged.setdefault(reg, set()).update(defs)
        return merged

    def transfer(state, row, index):
        result = {reg: set(defs) for reg, defs in state.items()}
        asm = row.get("assembly", "").strip()
        if call_re.match(asm):
            for reg in caller_saved:
                result.pop(reg, None)
            result["x0"] = {("call_return", index, row.get("address"), asm)}
            result.pop("NZCV", None)
        else:
            for reg in written_registers(asm):
                result[reg] = {("instruction", index, row.get("address"), asm)}
            if flags_re.match(asm):
                result["NZCV"] = {("instruction", index, row.get("address"), asm)}
        return result

    limit = max(8, len(blocks) * 4)
    for _ in range(limit):
        changed = False
        for block in blocks:
            bid = block["block_index"]
            new_in = merge([outs[p] for p in preds.get(bid, [])])
            if bid == 0:
                new_in = merge([new_in, {}])
            state = {reg: set(defs) for reg, defs in new_in.items()}
            for idx in range(block["start_index"], block["end_index"] + 1):
                state = transfer(state, instructions[idx], idx)
            if new_in != ins[bid] or state != outs[bid]:
                ins[bid], outs[bid], changed = new_in, state, True
        if not changed:
            break

    state = {reg: set(defs) for reg, defs in ins[target_block["block_index"]].items()}
    for idx in range(target_block["start_index"], branch_index):
        state = transfer(state, instructions[idx], idx)

    def serialize(reg, definitions):
        rows = [{"instruction_index": idx, "instruction": addr, "assembly": asm,
                 "source_kind": "call_return_value" if kind == "call_return" else "instruction_definition"}
                for kind, idx, addr, asm in sorted(definitions, key=lambda item: item[1])]
        return {"register": reg, "definitions": rows,
                "source_kind": ("cfg_reaching_definitions_at_merge" if len(rows) > 1
                                else "cfg_reaching_definitions" if rows
                                else "function_entry_value_or_unresolved_predecessor")}

    nzcv_defs = state.get("NZCV", set()) if mnemonic.startswith("b.") else set()
    return {
        "branch_assembly": branch_asm,
        "tested_register_sources": [serialize(reg, state.get(reg, set())) for reg in tested],
        "nzcv_source": ({"definitions": [
            {"instruction_index": idx, "instruction": addr, "assembly": asm}
            for _kind, idx, addr, asm in sorted(nzcv_defs, key=lambda item: item[1])
        ], "source_kind": "cfg_reaching_nzcv_definitions" if nzcv_defs else "nzcv_entry_or_unresolved"}
            if mnemonic.startswith("b.") else None),
        "cfg_block_index": target_block["block_index"],
        "classification": "bounded_intraprocedural_cfg_reaching_definitions_not_value_evaluation",
        "limitations": [
            "register_aliasing_and_partial_register_semantics_are_conservative",
            "indirect_branch_edges_and_out_of_window_targets_are_unresolved",
            "call_return_values_are_not_semantically_interpreted",
            "merged_definitions_are_not_path_condition_evaluated",
        ],
    }


def annotate_sequence_cfg(sequence, cfg, address_to_index):
    """Attach the bounded CFG block containing a call-site observation."""
    call_index = address_to_index.get(str(sequence.get("call_instruction", "")).lower())
    if call_index is None:
        sequence["cfg_location"] = {"classification": "call_site_not_mapped"}
        return
    block = next((row for row in cfg["basic_blocks"]
                  if row["start_index"] <= call_index <= row["end_index"]), None)
    if block is None:
        sequence["cfg_location"] = {"classification": "call_site_not_mapped"}
    else:
        adjacency = {}
        for edge in cfg["edges"]:
            adjacency.setdefault(edge["from"], []).append(edge["to"])

        def can_reach(start_block, target_block):
            pending = [start_block]
            visited = set()
            while pending:
                current = pending.pop()
                if current == target_block:
                    return True
                if current in visited:
                    continue
                visited.add(current)
                pending.extend(adjacency.get(current, []))
            return False

        controlling_branches = []
        for candidate in cfg["basic_blocks"]:
            if candidate["terminator_branch_kind"] != "conditional":
                continue
            if candidate["block_index"] == block["block_index"]:
                continue
            successors = candidate["successors"]
            reachability = [
                {"successor_block": successor,
                 "can_reach_call_block": can_reach(successor, block["block_index"])}
                for successor in successors
            ]
            outcomes = {item["can_reach_call_block"] for item in reachability}
            if len(outcomes) > 1:
                controlling_branches.append({
                    "branch_block_index": candidate["block_index"],
                    "branch_instruction": candidate["end_address"],
                    "branch_assembly": candidate["terminator_assembly"],
                    "condition_sources": trace_branch_condition_sources_cfg(sequence["_instructions"], candidate["end_index"], cfg),
                    "successor_reachability": reachability,
                    "classification": "conditional_branch_controls_call_in_bounded_cfg",
                })

        sequence["cfg_location"] = {
            "block_index": block["block_index"],
            "block_start_address": block["start_address"],
            "block_end_address": block["end_address"],
            "reachable_from_entry": block["reachable_from_entry"],
            "successors": block["successors"],
            "conditional_branch_controls": controlling_branches,
            "classification": "bounded_cfg_block_membership_not_runtime_reachability",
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

    control_flow_graphs = []
    cfg_by_function = {}
    for function in data.get("functions", []):
        instructions = function.get("instructions", [])
        cfg = build_control_flow_graph(instructions)
        function_address = function.get("function_address")
        cfg_by_function[function_address] = cfg
        address_to_index = {
            str(row.get("address", "")).lower(): index
            for index, row in enumerate(instructions)
        }
        for sequence in relay_sequences + dispatch_sequences:
            if sequence.get("function_address") == function_address:
                sequence["_instructions"] = instructions
                annotate_sequence_cfg(sequence, cfg, address_to_index)
                sequence.pop("_instructions", None)
        control_flow_graphs.append({
            "function_address": function_address,
            **cfg,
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
        "control_flow_graphs": control_flow_graphs,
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
