from scripts.audit_callback_pair_flow import analyze_callback_pairs


def test_correlates_callback_context_pair_store_and_load_across_functions():
    data = {
        "functions": [
            {"function_address": "0x1000", "instructions": [
                {"address": "0x1010", "assembly": "stp x8, x20, [x22, #0x198]"},
                {"address": "0x1014", "assembly": "blr x8"},
            ]},
            {"function_address": "0x2000", "instructions": [
                {"address": "0x2010", "assembly": "ldp x8, x20, [x22, #0x198]"},
                {"address": "0x2014", "assembly": "blr x8"},
            ]},
        ]
    }
    result = analyze_callback_pairs(data)
    assert result["cross_function_pair_count"] == 1
    pair = result["cross_function_correlations"][0]
    assert pair["field_offset"] == "0x198"
    assert pair["register_pair"] == ["x8", "x20"]
    assert pair["stores"][0]["followed_by_indirect_call"] is True
    assert pair["loads"][0]["followed_by_indirect_call"] is True


def test_does_not_correlate_different_register_pairs_or_offsets():
    data = {
        "functions": [
            {"function_address": "0x1000", "instructions": [
                {"address": "0x1010", "assembly": "stp x8, x20, [x22, #0x198]"},
            ]},
            {"function_address": "0x2000", "instructions": [
                {"address": "0x2010", "assembly": "ldp x9, x20, [x22, #0x198]"},
                {"address": "0x2020", "assembly": "ldp x8, x20, [x22, #0x1a8]"},
            ]},
        ]
    }
    result = analyze_callback_pairs(data)
    assert result["cross_function_pair_count"] == 0


def test_marks_cross_function_base_registers_as_inherited_not_same_object_proof():
    data = {
        "functions": [
            {"function_address": "0x1000", "instructions": [
                {"address": "0x1010", "assembly": "stp x8, x20, [x22, #0x198]"},
                {"address": "0x1014", "assembly": "blr x8"},
            ]},
            {"function_address": "0x2000", "instructions": [
                {"address": "0x2010", "assembly": "ldp x8, x20, [x22, #0x198]"},
                {"address": "0x2014", "assembly": "blr x8"},
            ]},
        ]
    }
    result = analyze_callback_pairs(data)
    pair = result["cross_function_correlations"][0]
    assert pair["stores"][0]["base_origin"]["classification"] == "inherited_at_function_entry"
    assert pair["loads"][0]["base_origin"]["classification"] == "inherited_at_function_entry"


def test_reports_same_function_base_register_reassignment():
    data = {"functions": [{"function_address": "0x1000", "instructions": [
        {"address": "0x1004", "assembly": "mov x22, x0"},
        {"address": "0x1008", "assembly": "stp x8, x20, [x22, #0x198]"},
    ]}]}
    result = analyze_callback_pairs(data)
    origin = result["observations"][0]["base_origin"]
    assert origin == {"classification": "same_function_write", "instruction": "0x1004", "assembly": "mov x22, x0"}

def test_detects_base_register_written_as_second_destination_of_pair_load():
    data = {"functions": [{"function_address": "0x1000", "instructions": [
        {"address": "0x1004", "assembly": "ldp x21, x22, [sp, #0x20]"},
        {"address": "0x1008", "assembly": "stp x8, x20, [x22, #0x198]"},
    ]}]}
    result = analyze_callback_pairs(data)
    origin = result["observations"][0]["base_origin"]
    assert origin == {
        "classification": "same_function_write",
        "instruction": "0x1004",
        "assembly": "ldp x21, x22, [sp, #0x20]",
    }


def test_classifies_x22_as_callee_saved_and_records_stack_preservation():
    data = {"functions": [{"function_address": "0x1000", "instructions": [
        {"address": "0x1004", "assembly": "str x22, [sp, #0x68]"},
        {"address": "0x1008", "assembly": "stp x8, x20, [x22, #0x198]"},
    ]}]}
    result = analyze_callback_pairs(data)
    abi = result["observations"][0]["base_register_abi"]
    assert abi == {
        "abi_classification": "arm64_callee_saved",
        "saved_to_stack_before_observation": True,
        "stack_save": {
            "instruction": "0x1004",
            "assembly": "str x22, [sp, #0x68]",
        },
    }


def test_does_not_classify_caller_saved_x8_as_callee_saved():
    data = {"functions": [{"function_address": "0x1000", "instructions": [
        {"address": "0x1004", "assembly": "stp x20, x21, [x8, #0x198]"},
    ]}]}
    result = analyze_callback_pairs(data)
    abi = result["observations"][0]["base_register_abi"]
    assert abi["abi_classification"] == "not_arm64_callee_saved"
    assert abi["saved_to_stack_before_observation"] is False

def test_detects_callee_saved_register_in_stack_pair_store():
    data = {"functions": [{"function_address": "0x1000", "instructions": [
        {"address": "0x1004", "assembly": "stp x21, x22, [sp, #0x20]"},
        {"address": "0x1008", "assembly": "stp x8, x20, [x22, #0x198]"},
    ]}]}
    result = analyze_callback_pairs(data)
    abi = result["observations"][0]["base_register_abi"]
    assert abi == {
        "abi_classification": "arm64_callee_saved",
        "saved_to_stack_before_observation": True,
        "stack_save": {
            "instruction": "0x1004",
            "assembly": "stp x21, x22, [sp, #0x20]",
        },
    }


def test_does_not_attribute_blr_after_callback_register_is_overwritten():
    data = {"functions": [{"function_address": "0x1000", "instructions": [
        {"address": "0x1004", "assembly": "ldp x8, x20, [x22, #0x198]"},
        {"address": "0x1008", "assembly": "mov x8, x0"},
        {"address": "0x100c", "assembly": "blr x8"},
    ]}]}
    result = analyze_callback_pairs(data)
    observation = result["observations"][0]
    assert observation["followed_by_indirect_call"] is False
    assert observation["indirect_call_instruction"] is None


def test_keeps_blr_correlation_when_only_another_register_is_overwritten():
    data = {"functions": [{"function_address": "0x1000", "instructions": [
        {"address": "0x1004", "assembly": "ldp x8, x20, [x22, #0x198]"},
        {"address": "0x1008", "assembly": "mov x9, x0"},
        {"address": "0x100c", "assembly": "blr x8"},
    ]}]}
    result = analyze_callback_pairs(data)
    observation = result["observations"][0]
    assert observation["followed_by_indirect_call"] is True
    assert observation["indirect_call_instruction"] == "0x100c"


def test_reports_offset_only_layout_candidate_when_register_allocation_differs():
    data = {"functions": [
        {"function_address": "0x1000", "instructions": [
            {"address": "0x1010", "assembly": "stp x8, x20, [x22, #0x198]"},
        ]},
        {"function_address": "0x2000", "instructions": [
            {"address": "0x2010", "assembly": "ldp x9, x21, [x24, #0x198]"},
        ]},
    ]}
    result = analyze_callback_pairs(data)
    assert result["cross_function_pair_count"] == 0
    assert result["offset_layout_candidate_count"] == 1
    candidate = result["offset_layout_candidates"][0]
    assert candidate["field_offset"] == "0x198"
    assert candidate["register_pair_width"] == 2
    assert candidate["classification"] == "offset_only_layout_candidate_not_identity"
    assert candidate["store_function_addresses"] == ["0x1000"]
    assert candidate["load_function_addresses"] == ["0x2000"]


def test_detects_callback_pair_relay_and_matching_dispatch_across_functions():
    data = {"functions": [
        {"function_address": "0x1000", "instructions": [
            {"address": "0x1004", "assembly": "ldp x8, x20, [x22, #0x60]"},
            {"address": "0x1008", "assembly": "stp x8, x20, [x22, #0x198]"},
            {"address": "0x100c", "assembly": "blr x8"},
        ]},
        {"function_address": "0x2000", "instructions": [
            {"address": "0x2004", "assembly": "ldp x8, x20, [x22, #0x198]"},
            {"address": "0x2008", "assembly": "blr x8"},
        ]},
    ]}
    result = analyze_callback_pairs(data)
    assert result["callback_pair_relay_sequence_count"] == 1
    assert result["callback_pair_dispatch_sequence_count"] == 1
    assert result["cross_function_relay_match_count"] == 1
    match = result["cross_function_relay_matches"][0]
    assert match["field_offset"] == "0x198"
    assert match["classification"] == "matching_callback_pair_relay_and_dispatch_shape_not_object_identity"



def test_records_nearby_conditional_branch_evidence_without_claiming_reachability():
    data = {"functions": [
        {"function_address": "0x1000", "instructions": [
            {"address": "0x1000", "assembly": "cmp w8, #0x1"},
            {"address": "0x1004", "assembly": "b.ne 0x1020"},
            {"address": "0x1008", "assembly": "ldp x8, x20, [x22, #0x60]"},
            {"address": "0x100c", "assembly": "stp x8, x20, [x22, #0x198]"},
            {"address": "0x1010", "assembly": "blr x8"},
            {"address": "0x1014", "assembly": "tbz w0, #0x0, 0x1020"},
            {"address": "0x1020", "assembly": "ret"},
        ]},
        {"function_address": "0x2000", "instructions": [
            {"address": "0x2000", "assembly": "tbz w8, #0x0, 0x2020"},
            {"address": "0x2004", "assembly": "ldp x8, x20, [x22, #0x198]"},
            {"address": "0x2008", "assembly": "blr x8"},
            {"address": "0x200c", "assembly": "cbz w0, 0x2020"},
            {"address": "0x2020", "assembly": "ret"},
        ]},
    ]}
    result = analyze_callback_pairs(data)
    relay = result["callback_pair_relay_sequences"][0]
    dispatch = result["callback_pair_dispatch_sequences"][0]
    assert relay["branch_evidence"]["classification"] == "nearby_branch_target_indexed_not_full_cfg_proof"
    assert relay["branch_evidence"]["preceding_conditional_branches"][-1]["assembly"] == "b.ne 0x1020"
    assert relay["branch_evidence"]["preceding_conditional_branches"][-1]["target_relation_to_call"] == "target_at_or_after_call"
    assert relay["branch_evidence"]["following_conditional_branches"][0]["assembly"] == "tbz w0, #0x0, 0x1020"
    assert dispatch["branch_evidence"]["preceding_conditional_branches"][-1]["assembly"] == "tbz w8, #0x0, 0x2020"
    assert dispatch["branch_evidence"]["following_conditional_branches"][0]["assembly"] == "cbz w0, 0x2020"
    assert dispatch["branch_evidence"]["following_conditional_branches"][0]["target_relation_to_call"] == "target_at_or_after_call"




def test_cfg_branch_provenance_resolves_definitions_across_join():
    from scripts.audit_callback_pair_flow import build_control_flow_graph, trace_branch_condition_sources_cfg
    instructions = [
        {"address": "0x1000", "assembly": "cbz w0, 0x1010"},
        {"address": "0x1004", "assembly": "ldr x21, [x22, #0x130]"},
        {"address": "0x1008", "assembly": "b 0x1014"},
        {"address": "0x1010", "assembly": "mov x21, x19"},
        {"address": "0x1014", "assembly": "cbz x21, 0x1020"},
        {"address": "0x1018", "assembly": "ret"},
        {"address": "0x1020", "assembly": "ret"},
    ]
    cfg = build_control_flow_graph(instructions)
    result = trace_branch_condition_sources_cfg(instructions, 4, cfg)
    source = result["tested_register_sources"][0]
    assert source["source_kind"] == "cfg_reaching_definitions_at_merge"
    assert {row["assembly"] for row in source["definitions"]} == {
        "ldr x21, [x22, #0x130]", "mov x21, x19"
    }


def test_cfg_branch_provenance_tracks_call_return_in_x0():
    from scripts.audit_callback_pair_flow import build_control_flow_graph, trace_branch_condition_sources_cfg
    instructions = [
        {"address": "0x2000", "assembly": "bl 0x9000"},
        {"address": "0x2004", "assembly": "cbz w0, 0x2010"},
        {"address": "0x2008", "assembly": "ret"},
        {"address": "0x2010", "assembly": "ret"},
    ]
    cfg = build_control_flow_graph(instructions)
    result = trace_branch_condition_sources_cfg(instructions, 1, cfg)
    source = result["tested_register_sources"][0]
    assert source["definitions"][0]["source_kind"] == "call_return_value"
    assert source["definitions"][0]["assembly"] == "bl 0x9000"


def test_builds_bounded_cfg_with_conditional_taken_and_fallthrough_edges():
    from scripts.audit_callback_pair_flow import build_control_flow_graph

    instructions = [
        {"address": "0x1000", "assembly": "cmp w8, #0x0"},
        {"address": "0x1004", "assembly": "b.eq 0x1010"},
        {"address": "0x1008", "assembly": "blr x8"},
        {"address": "0x100c", "assembly": "b 0x1014"},
        {"address": "0x1010", "assembly": "mov x0, x1"},
        {"address": "0x1014", "assembly": "ret"},
    ]
    cfg = build_control_flow_graph(instructions)
    assert len(cfg["basic_blocks"]) == 4
    assert {"from": 0, "to": 2, "kind": "conditional_taken"} in cfg["edges"]
    assert {"from": 0, "to": 1, "kind": "conditional_fallthrough"} in cfg["edges"]
    assert {"from": 1, "to": 3, "kind": "unconditional"} in cfg["edges"]
    assert cfg["reachable_block_indices"] == [0, 1, 2, 3]


def test_bounded_cfg_marks_out_of_window_targets_and_dead_fallthrough():
    from scripts.audit_callback_pair_flow import build_control_flow_graph

    instructions = [
        {"address": "0x2000", "assembly": "b 0x9000"},
        {"address": "0x2004", "assembly": "ret"},
    ]
    cfg = build_control_flow_graph(instructions)
    assert cfg["reachable_block_indices"] == [0]
    assert cfg["unresolved_branch_targets"] == [{
        "instruction": "0x2000",
        "target": "0x9000",
        "branch_kind": "unconditional",
        "reason": "target_not_in_function_window",
    }]
    assert cfg["classification"] == "bounded_intraprocedural_cfg_direct_branches_only"


def test_callback_relay_and_dispatch_report_cfg_block_membership():
    data = {"functions": [
        {"function_address": "0x3000", "instructions": [
            {"address": "0x3000", "assembly": "cbz w0, 0x3010"},
            {"address": "0x3004", "assembly": "ldp x8, x20, [x22, #0x60]"},
            {"address": "0x3008", "assembly": "stp x8, x20, [x22, #0x198]"},
            {"address": "0x300c", "assembly": "blr x8"},
            {"address": "0x3010", "assembly": "ret"},
        ]},
        {"function_address": "0x4000", "instructions": [
            {"address": "0x4000", "assembly": "ldp x8, x20, [x22, #0x198]"},
            {"address": "0x4004", "assembly": "blr x8"},
            {"address": "0x4008", "assembly": "ret"},
        ]},
    ]}
    result = analyze_callback_pairs(data)
    relay = result["callback_pair_relay_sequences"][0]
    dispatch = result["callback_pair_dispatch_sequences"][0]
    assert relay["cfg_location"]["classification"] == "bounded_cfg_block_membership_not_runtime_reachability"
    assert relay["cfg_location"]["reachable_from_entry"] is True
    assert dispatch["cfg_location"]["reachable_from_entry"] is True
    assert len(result["control_flow_graphs"]) == 2



def test_bounded_cfg_computes_dominators_across_branch_join():
    from scripts.audit_callback_pair_flow import build_control_flow_graph

    instructions = [
        {"address": "0x5000", "assembly": "cbz w0, 0x500c"},
        {"address": "0x5004", "assembly": "mov x1, x2"},
        {"address": "0x5008", "assembly": "b 0x5010"},
        {"address": "0x500c", "assembly": "mov x1, x3"},
        {"address": "0x5010", "assembly": "blr x8"},
        {"address": "0x5014", "assembly": "ret"},
    ]
    cfg = build_control_flow_graph(instructions)
    blocks = {b["start_address"]: b for b in cfg["basic_blocks"]}
    join = blocks["0x5010"]
    assert join["dominator_block_indices"] == [0, 3]
    assert join["immediate_dominator"] == 0
    assert blocks["0x5004"]["dominator_block_indices"] == [0, 1]
    assert blocks["0x500c"]["dominator_block_indices"] == [0, 2]


def test_maps_conditional_branch_that_controls_callback_dispatch():
    data = {"functions": [{
        "function_address": "0x1000",
        "instructions": [
            {"address": "0x1000", "assembly": "cbz w0, 0x100c"},
            {"address": "0x1004", "assembly": "ldp x8, x20, [x22, #0x198]"},
            {"address": "0x1008", "assembly": "blr x8"},
            {"address": "0x100c", "assembly": "ret"},
        ],
    }]}
    result = analyze_callback_pairs(data)
    dispatch = result["callback_pair_dispatch_sequences"][0]
    controls = dispatch["cfg_location"]["conditional_branch_controls"]
    assert len(controls) == 1
    assert controls[0]["branch_instruction"] == "0x1000"
    assert controls[0]["branch_assembly"] == "cbz w0, 0x100c"
    assert controls[0]["classification"] == "conditional_branch_controls_call_in_bounded_cfg"
    assert sorted(item["can_reach_call_block"] for item in controls[0]["successor_reachability"]) == [False, True]



def test_traces_branch_condition_register_and_nzcv_producers():
    from scripts.audit_callback_pair_flow import trace_branch_condition_sources

    instructions = [
        {"address": "0x1000", "assembly": "ldrb w8, [x22, #0xb3]"},
        {"address": "0x1004", "assembly": "bl 0x2000"},
        {"address": "0x1008", "assembly": "tbz w0, #0x0, 0x1020"},
        {"address": "0x100c", "assembly": "cmp w8, #0x1"},
        {"address": "0x1010", "assembly": "b.ne 0x1020"},
    ]
    call_result = trace_branch_condition_sources(instructions, 2)
    assert call_result["tested_register_sources"][0]["source_kind"] == "call_return_value_x0"
    assert call_result["tested_register_sources"][0]["instruction"] == "0x1004"
    flag_result = trace_branch_condition_sources(instructions, 4)
    assert flag_result["nzcv_source"]["instruction"] == "0x100c"


def test_traces_object_field_loaded_into_tested_register():
    from scripts.audit_callback_pair_flow import trace_branch_condition_sources

    instructions = [
        {"address": "0x3000", "assembly": "ldr x21, [x22, #0x130]"},
        {"address": "0x3004", "assembly": "cbz x21, 0x3010"},
    ]
    result = trace_branch_condition_sources(instructions, 1)
    source = result["tested_register_sources"][0]
    assert source["instruction"] == "0x3000"
    assert source["source_kind"] == "nearest_visible_same_function_definition"



def test_branch_condition_provenance_reaches_early_callee_saved_load():
    from scripts.audit_callback_pair_flow import trace_branch_condition_sources

    instructions = [
        {"address": "0x4000", "assembly": "ldr x21, [x22, #0x130]"},
    ]
    instructions.extend(
        {"address": hex(0x4004 + index * 4), "assembly": "nop"}
        for index in range(40)
    )
    instructions.append({"address": "0x40a8", "assembly": "cbz x21, 0x40b0"})
    result = trace_branch_condition_sources(instructions, len(instructions) - 1)
    source = result["tested_register_sources"][0]
    assert source["instruction"] == "0x4000"
    assert source["assembly"] == "ldr x21, [x22, #0x130]"
