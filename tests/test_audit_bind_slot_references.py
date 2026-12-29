from scripts.audit_bind_slot_references import build_slot_metadata, parse_instruction_references


def test_resolves_adrp_add_ldr_to_exact_bind_slot():
    slots = {0x10012018: [{"framework": "FinanceKit", "symbol": "$sFinanceStore", "weak_import": False}]}
    lines = [
        "0000000100001000 <_caller>:",
        "100001000: adrp x8, 0x10012000",
        "100001004: add x8, x8, #0x18",
        "100001008: ldr x9, [x8]",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 1
    assert result["referenced_slot_count"] == 1
    assert result["unreferenced_bind_slot_count"] == 0
    assert result["hits"][0]["bind_slot_vm_address"] == "0x10012018"
    assert result["hits"][0]["function"] == "_caller"


def test_ldr_displacement_and_register_clobber_are_handled():
    slots = {0x20004028: [{"framework": "Observation", "symbol": "$sObservable", "weak_import": False}]}
    good = [
        "20000000: adrp x10, 0x20004000",
        "20000004: ldr x11, [x10, #0x28]",
    ]
    assert parse_instruction_references(good, slots)["reference_count"] == 1
    clobbered = [
        "20000000: adrp x10, 0x20004000",
        "20000004: mov x10, x12",
        "20000008: ldr x11, [x10, #0x28]",
    ]
    result = parse_instruction_references(clobbered, slots)
    assert result["reference_count"] == 0
    assert result["unreferenced_bind_slot_count"] == 1


def test_builds_metadata_for_all_symbol_bind_sites():
    report = {"targets": {"Observation": {"symbol_bind_sites": {"$sObservable": {
        "weak_import": False, "vm_addresses": ["0x1000", "0x1008"]
    }}}}}
    slots = build_slot_metadata(report)
    assert sorted(slots) == [0x1000, 0x1008]
    assert slots[0x1008][0]["symbol"] == "$sObservable"


def test_deduplicates_identical_metadata_for_reused_bind_slot():
    report = {"targets": {
        "AppIntents": {"symbol_bind_sites": {
            "$sIntent": {"weak_import": False, "vm_addresses": ["0x2000", "0x2000"]}
        }},
    }}
    slots = build_slot_metadata(report)
    assert slots[0x2000] == [{
        "framework": "AppIntents",
        "symbol": "$sIntent",
        "weak_import": False,
    }]


def test_deduplicates_identical_indirect_branch_observations():
    metadata = {"framework": "AppIntents", "symbol": "$sIntentPolicy", "weak_import": False}
    slots = {0x30002000: [metadata, dict(metadata)]}
    lines = [
        "30000000: adrp x8, 0x30002000",
        "30000004: ldr x2, [x8]",
        "30000008: br x2",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["indirect_call_count"] == 1
    assert len(result["indirect_calls"]) == 1
    assert result["indirect_calls"][0]["instruction_address"] == "0x30000008"


def test_tracks_common_arm64_register_copy_aliases_to_indirect_branch():
    metadata = {"framework": "Observation", "symbol": "$sObservable", "weak_import": False}
    slots = {0x40002000: [metadata]}
    cases = [
        ["40000000: adrp x8, 0x40002000",
         "40000004: ldr x9, [x8]",
         "40000008: orr x10, xzr, x9",
         "4000000c: blr x10"],
        ["40000000: adrp x8, 0x40002000",
         "40000004: ldr x9, [x8]",
         "40000008: add x10, x9, #0",
         "4000000c: blr x10"],
        ["40000000: adrp x8, 0x40002000",
         "40000004: ldr x9, [x8]",
         "40000008: lsl x10, x9, #0",
         "4000000c: blr x10"],
    ]
    for lines in cases:
        result = parse_instruction_references(lines, slots)
        assert result["indirect_call_count"] == 1
        assert result["indirect_calls"][0]["instruction_address"] == "0x4000000c"


def test_tracks_signed_sub_and_ldur_offsets_to_bind_slot():
    metadata = {"framework": "FinanceKit", "symbol": "$sFinanceStore", "weak_import": False}
    slots = {
        0x50001FF8: [metadata],
        0x50002018: [dict(metadata, symbol="$sFinanceAccount")],
    }
    lines = [
        "50000000: adrp x8, 0x50002000",
        "50000004: sub x9, x8, #0x8",
        "50000008: ldur x10, [x9, #0x0]",
        "5000000c: adrp x11, 0x50002000",
        "50000010: ldur x12, [x11, #0x18]",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 2
    assert {hit["bind_slot_vm_address"] for hit in result["hits"]} == {
        "0x50001ff8", "0x50002018"
    }


def test_sub_register_clobber_does_not_retain_stale_address():
    slots = {0x60001ff8: [{"framework": "Observation", "symbol": "$sObservable", "weak_import": False}]}
    lines = [
        "60000000: adrp x8, 0x60002000",
        "60000004: sub x8, x12, #0x8",
        "60000008: ldur x9, [x8, #0x0]",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 0
    assert result["unreferenced_bind_slot_count"] == 1



def test_tracks_adr_direct_address_to_bind_slot():
    metadata = {"framework": "Observation", "symbol": "$sObservable", "weak_import": False}
    slots = {0x70001234: [metadata]}
    lines = [
        "70000000: adr x8, #0x70001234",
        "70000004: ldr x9, [x8]",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 1
    assert result["hits"][0]["bind_slot_vm_address"] == "0x70001234"


def test_adr_overwrites_stale_address_provenance():
    slots = {0x71001234: [{"framework": "Observation", "symbol": "$sObservable", "weak_import": False}]}
    lines = [
        "71000000: adrp x8, 0x71001000",
        "71000004: adr x8, #0x71002000",
        "71000008: ldr x9, [x8, #0x234]",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 0
    assert result["unreferenced_bind_slot_count"] == 1



def test_tracks_ldp_and_ldnp_pair_loads_from_adjacent_bind_slots():
    first = {"framework": "ActivityKit", "symbol": "$sActivityOne", "weak_import": False}
    second = {"framework": "ActivityKit", "symbol": "$sActivityTwo", "weak_import": False}
    slots = {0x80002010: [first], 0x80002018: [second]}
    cases = [
        ["80000000: adrp x10, 0x80002000",
         "80000004: ldp x8, x9, [x10, #0x10]",
         "80000008: blr x9"],
        ["80000000: adrp x10, 0x80002000",
         "80000004: ldnp x8, x9, [x10, #0x10]",
         "80000008: blr x9"],
    ]
    for lines in cases:
        result = parse_instruction_references(lines, slots)
        assert result["reference_count"] == 2
        assert {hit["bind_slot_vm_address"] for hit in result["hits"]} == {
            "0x80002010", "0x80002018"
        }
        assert result["indirect_call_count"] == 1
        assert result["indirect_calls"][0]["symbol"] == "$sActivityTwo"


def test_pair_load_clobbers_both_destinations_when_base_is_unknown():
    slots = {0x81002010: [{"framework": "ActivityKit", "symbol": "$sActivityOne", "weak_import": False}]}
    lines = [
        "81000000: mov x10, x11",
        "81000004: ldp x8, x9, [x10, #0x10]",
        "81000008: blr x9",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 0
    assert result["indirect_call_count"] == 0


def test_tracks_register_offset_ldr_with_movz_and_movk_index():
    metadata = {"framework": "AppIntents", "symbol": "$sIndexedIntent", "weak_import": False}
    slots = {0x90082010: [metadata]}
    lines = [
        "90000000: adrp x8, 0x90002000",
        "90000004: movz x9, #0x2",
        "90000008: movk x9, #0x1, lsl #16",
        "9000000c: ldr x10, [x8, x9, lsl #3]",
        "90000010: blr x10",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 1
    assert result["hits"][0]["bind_slot_vm_address"] == "0x90082010"
    assert result["hits"][0]["addressing"] == "register-offset"
    assert result["indirect_call_count"] == 1
    assert result["indirect_calls"][0]["symbol"] == "$sIndexedIntent"


def test_register_offset_ldr_does_not_guess_unknown_index_or_stale_value():
    slots = {0x91002020: [{"framework": "Observation", "symbol": "$sObservable", "weak_import": False}]}
    lines = [
        "91000000: adrp x8, 0x91002000",
        "91000004: movz x9, #0x4",
        "91000008: mov x9, x11",
        "9100000c: ldr x10, [x8, x9, lsl #3]",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 0
    assert result["unreferenced_bind_slot_count"] == 1


def test_add_register_offset_can_materialize_exact_bind_slot_address():
    metadata = {"framework": "FinanceKit", "symbol": "$sAccount", "weak_import": False}
    slots = {0x92002018: [metadata]}
    lines = [
        "92000000: adrp x8, 0x92002000",
        "92000004: movz x9, #0x3",
        "92000008: add x10, x8, x9, lsl #3",
        "9200000c: ldr x11, [x10]",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 1
    assert result["hits"][0]["bind_slot_vm_address"] == "0x92002018"


def test_clears_register_provenance_at_function_start_boundaries():
    slots = {0x2000: [{
        "framework": "AppIntents",
        "symbol": "$sIntent",
        "weak_import": False,
    }]}
    lines = [
        "1000: adrp x8, 0x2000",
        # No symbol label is emitted for this second local function.
        "1010: ldr x9, [x8]",
    ]
    result = parse_instruction_references(
        lines, slots, function_starts=[0x1000, 0x1010]
    )
    assert result["reference_count"] == 0
    assert result["referenced_slot_count"] == 0
    assert result["unreferenced_bind_slot_count"] == 1
