from scripts.audit_indirect_branches import scan_indirect_branches


def test_indexes_blr_and_br_inside_selected_functions():
    lines = [
        "1000: blr x8",
        "1004: br x9",
        "2000: blr x10",
        "2004: ret",
    ]
    result = scan_indirect_branches(lines, [0x1000, 0x2000], [0x1000, 0x3000])
    assert result["instruction_count"] == 4
    assert result["blr_count"] == 2
    assert result["br_count"] == 1
    assert result["targets_with_indirect_branches"] == 1
    first_sites = result["targets"][0]["sites"]
    assert [(site["instruction"], site["classification"], site["symbol"]) for site in first_sites] == [
        ("0x1000", "unresolved_indirect_target", None),
        ("0x1004", "unresolved_indirect_target", None),
    ]
    assert first_sites[1]["preceding_instructions"] == [
        {"address": "0x1000", "assembly": "blr x8"}
    ]
    assert result["targets"][1]["indirect_branch_count"] == 0


def test_handles_raw_bytes_and_function_boundaries():
    lines = [
        "1000: d63f0000  blr x0",
        "2000: d61f0000  br x0",
    ]
    result = scan_indirect_branches(lines, [0x1000, 0x2000], [0x1000])
    assert result["targets"][0]["blr_count"] == 1
    assert result["targets"][0]["br_count"] == 0

def test_counts_pointer_authenticated_indirect_branches():
    lines = [
        "3000: blraa x16, x17",
        "3004: braaz x16",
    ]
    result = scan_indirect_branches(lines, [0x3000], [0x3000])
    row = result["targets"][0]
    assert result["blr_count"] == 1
    assert result["br_count"] == 1
    assert result["indirect_branch_count"] == 2
    assert row["mnemonic_counts"]["blraa"] == 1
    assert row["mnemonic_counts"]["braaz"] == 1


def test_preserves_register_definition_window_before_indirect_call():
    lines = [
        "4000: adrp x16, 0x9000",
        "4004: ldr x16, [x16, #0x120]",
        "4008: blr x16",
        "5000: blr x9",
    ]
    result = scan_indirect_branches(lines, [0x4000, 0x5000], [0x4000, 0x5000])
    first, second = result["targets"]
    assert first["sites"][0]["preceding_instructions"] == [
        {"address": "0x4000", "assembly": "adrp x16, 0x9000"},
        {"address": "0x4004", "assembly": "ldr x16, [x16, #0x120]"},
    ]
    assert second["sites"][0]["preceding_instructions"] == []


def test_classifies_literal_pool_stack_check_and_leaves_dynamic_dispatch_unresolved():
    lines = [
        "6000: adrp x16, 98 ; 0x1000b8000",
        "6004: ldr x16, [x16, #0x4c8] ; literal pool symbol address: ___chkstk_darwin",
        "6008: blr x16",
        "7000: ldr x9, [x24, #0x8]",
        "7004: blr x9",
    ]
    result = scan_indirect_branches(lines, [0x6000, 0x7000], [0x6000, 0x7000])
    first, second = result["targets"]
    assert first["sites"][0]["classification"] == "compiler_stack_check"
    assert first["sites"][0]["symbol"] == "___chkstk_darwin"
    assert second["sites"][0]["classification"] == "object_field_load"
    assert second["sites"][0]["symbol"] is None
    assert second["sites"][0]["base_register"] == "x24"
    assert second["sites"][0]["field_offset"] == "0x8"


def test_classifies_pair_load_through_non_clobbering_store():
    lines = [
        "8000: ldp x8, x20, [x22, #0x60]",
        "8004: stp x8, x20, [x22, #0x198]",
        "8008: blr x8",
    ]
    result = scan_indirect_branches(lines, [0x8000], [0x8000])
    site = result["targets"][0]["sites"][0]
    assert site["classification"] == "object_field_load"
    assert site["load_instruction"] == "0x8000"
    assert site["load_mnemonic"] == "ldp"
    assert site["base_register"] == "x22"
    assert site["field_offset"] == "0x60"
    assert site["paired_destination"] == "x20"


def test_tracks_object_field_store_beyond_eight_instruction_context():
    lines = [
        "b000: ldp x8, x20, [x22, #0x60]",
        "b004: mov x0, x1",
        "b008: mov x2, x3",
        "b00c: mov x4, x5",
        "b010: mov x6, x7",
        "b014: mov x9, x10",
        "b018: mov x11, x12",
        "b01c: mov x13, x14",
        "b020: mov x15, x16",
        "b024: stp x8, x20, [x22, #0x198]",
        "b028: blr x8",
    ]
    result = scan_indirect_branches(lines, [0xb000], [0xb000])
    site = result["targets"][0]["sites"][0]
    assert site["classification"] == "object_field_load"
    assert site["function_scope_stores"] == [{
        "instruction": "0xb024",
        "mnemonic": "stp",
        "stored_registers": ["x8"],
        "destination_base_register": "x22",
        "destination_offset": "0x198",
    }]


def test_tracks_loaded_function_pointer_when_copied_to_another_object_field():
    lines = [
        "a000: ldp x8, x20, [x22, #0x60]",
        "a004: stp x8, x20, [x22, #0x198]",
        "a008: blr x8",
    ]
    result = scan_indirect_branches(lines, [0xa000], [0xa000])
    site = result["targets"][0]["sites"][0]
    assert site["classification"] == "object_field_load"
    assert site["function_scope_stores"] == [{
        "instruction": "0xa004",
        "mnemonic": "stp",
        "stored_registers": ["x8"],
        "destination_base_register": "x22",
        "destination_offset": "0x198",
    }]


def test_traces_object_base_register_to_stack_restored_callee_saved_value():
    lines = [
        "a100: ldp x22, x23, [sp, #0x30]",
        "a104: ldr x8, [x22, #0x60]",
        "a108: blr x8",
    ]
    result = scan_indirect_branches(lines, [0xa100], [0xa100])
    origin = result["targets"][0]["sites"][0]["base_register_origin"]
    assert origin["classification"] == "memory_loaded_register"
    assert origin["memory_base_register"] == "sp"
    assert origin["memory_offset"] == "0x30"
    assert origin["memory_base_origin"]["classification"] == "stack_pointer"


def test_base_register_trace_stops_at_caller_saved_call_clobber():
    lines = [
        "a200: bl helper",
        "a204: ldr x8, [x9, #0x18]",
        "a208: blr x8",
    ]
    result = scan_indirect_branches(lines, [0xa200], [0xa200])
    origin = result["targets"][0]["sites"][0]["base_register_origin"]
    assert origin["classification"] == "clobbered_by_call_before_visible_definition"


def test_does_not_trace_past_register_redefinition():
    lines = [
        "9000: ldr x8, [x22, #0x60]",
        "9004: mov x8, x0",
        "9008: blr x8",
    ]
    result = scan_indirect_branches(lines, [0x9000], [0x9000])
    site = result["targets"][0]["sites"][0]
    assert site["classification"] == "unresolved_indirect_target"
