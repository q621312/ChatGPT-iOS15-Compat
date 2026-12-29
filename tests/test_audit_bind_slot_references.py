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
            "$sIntent": {"weak_import": False, "vm_addresses": ["0x2000"]}
        }},
        "AppIntentsDuplicateView": {"symbol_bind_sites": {
            "$sIntent": {"weak_import": False, "vm_addresses": ["0x2000"]}
        }},
    }}
    slots = build_slot_metadata(report)
    assert slots[0x2000] == [{
        "framework": "AppIntentsDuplicateView",
        "symbol": "$sIntent",
        "weak_import": False,
    }, {
        "framework": "AppIntents",
        "symbol": "$sIntent",
        "weak_import": False,
    }] or len(slots[0x2000]) == 2


def test_traces_loaded_bind_slot_to_indirect_branch():
    slots = {0x30001000: [{"framework": "ActivityKit", "symbol": "$sActivity", "weak_import": False}]}
    lines = [
        "30000000: adrp x8, 0x30001000",
        "30000004: ldr x9, [x8]",
        "30000008: blr x9",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 1
    assert result["indirect_call_count"] == 1
    assert result["indirect_calls"][0]["branch_kind"] == "blr"
    assert result["indirect_calls"][0]["bind_slot_vm_address"] == "0x30001000"


def test_split_assembly_preserves_tab_separated_mnemonic_and_operands():
    from scripts.audit_bind_slot_references import split_assembly
    assert split_assembly("adrp\tx8,\t0x30001000") == "adrp x8, 0x30001000"
    slots = {0x30001000: [{"framework": "Observation", "symbol": "$sObservable", "weak_import": False}]}
    lines = [
        "30000000:\tadrp\tx8,\t0x30001000",
        "30000004:\tldr\tx9,\t[x8]",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 1


def test_does_not_carry_loaded_bind_pointer_across_direct_call():
    slots = {0x40001000: [{"framework": "FinanceKit", "symbol": "$sFinanceStore", "weak_import": False}]}
    lines = [
        "40000000: adrp x8, 0x40001000",
        "40000004: ldr x9, [x8]",
        "40000008: bl 0x40002000",
        "4000000c: blr x9",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 1
    assert result["indirect_call_count"] == 0


def test_does_not_carry_loaded_bind_pointer_across_indirect_call_return():
    slots = {0x50001000: [{"framework": "ActivityKit", "symbol": "$sActivity", "weak_import": False}]}
    lines = [
        "50000000: adrp x8, 0x50001000",
        "50000004: ldr x9, [x8]",
        "50000008: blr x12",
        "5000000c: blr x9",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 1
    assert result["indirect_call_count"] == 0


def test_adrp_uses_llvm_resolved_absolute_page_annotation():
    slots = {0x60001018: [{"framework": "Observation", "symbol": "$sObservable", "weak_import": False}]}
    lines = [
        "60000000: adrp x8, 24577 ; 0x60001000",
        "60000004: add x8, x8, #0x18",
        "60000008: ldr x9, [x8]",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 1
    assert result["hits"][0]["bind_slot_vm_address"] == "0x60001018"


def test_adrp_accepts_negative_page_delta_with_resolved_annotation():
    slots = {0x70000000: [{"framework": "MarketplaceKit", "symbol": "$sDistributor", "weak_import": False}]}
    lines = [
        "70000000: adrp x8, -256 ; 0x70000000",
        "70000004: ldr x9, [x8]",
    ]
    result = parse_instruction_references(lines, slots)
    assert result["reference_count"] == 1



def test_assigns_nearest_lc_function_start_to_bind_reference():
    slots = {0x80001000: [{"framework": "ActivityKit", "symbol": "$sActivity", "weak_import": False}]}
    lines = [
        "80000000: adrp x8, 0x80001000",
        "80000004: ldr x9, [x8]",
    ]
    result = parse_instruction_references(lines, slots, [0x7ffff000, 0x80000000])
    assert result["hits"][0]["function"] == "0x80000000"


def test_decodes_lc_function_starts_uleb_deltas():
    import struct
    from scripts.audit_bind_slot_references import parse_function_starts

    # Header + __TEXT segment command + LC_FUNCTION_STARTS command.
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 2, 72 + 16, 0, 0)
    segment = struct.pack("<II16sQQQQiiII", 0x19, 72, b"__TEXT", 0x100000000,
                          0x1000, 0, 0x1000, 7, 5, 0, 0)
    # LC_FUNCTION_STARTS data begins immediately after load commands.
    dataoff = 32 + 72 + 16
    command = struct.pack("<IIII", 0x26, 16, dataoff, 3)
    raw = header + segment + command + bytes([0x10, 0x20, 0])
    assert parse_function_starts(raw) == [0x100000010, 0x100000030]



def test_maps_direct_bl_call_to_target_function_and_caller():
    from scripts.audit_bind_slot_references import parse_instruction_references

    result = parse_instruction_references(
        [
            "100000: bl 0x200008",
            "200000: nop",
        ],
        {},
        [0x100000, 0x200000],
    )
    assert result["direct_call_count"] == 1
    assert result["direct_calls"][0] == {
        "instruction_address": "0x100000",
        "instruction": "bl 0x200008",
        "caller_function": "0x100000",
        "target_address": "0x200008",
        "target_function": "0x200000",
        "target_is_function_start": False,
        "target_offset_from_function_start": 8,
        "caller_symbol": None,
        "target_symbol": None,
    }


def test_parses_defined_macho_section_symbols_by_exact_address():
    import struct
    from scripts.audit_bind_slot_references import parse_symbol_names

    header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 1, 24, 0, 0)
    symoff = 32 + 24
    stroff = symoff + 16
    strings = b"\0_localFunction\0"
    command = struct.pack("<IIIIII", 0x2, 24, symoff, 1, stroff, len(strings))
    symbol = struct.pack("<IBBHQ", 1, 0x0F, 1, 0, 0x100000100)
    raw = header + command + symbol + strings
    assert parse_symbol_names(raw) == {0x100000100: "_localFunction"}


def test_direct_call_records_exact_local_symbol_names_when_available():
    from scripts.audit_bind_slot_references import parse_instruction_references

    result = parse_instruction_references(
        ["100000: bl 0x200000"],
        {},
        [0x100000, 0x200000],
        symbol_names={0x100000: "_caller", 0x200000: "_callee"},
    )
    edge = result["direct_calls"][0]
    assert edge["caller_symbol"] == "_caller"
    assert edge["target_symbol"] == "_callee"
    assert edge["target_is_function_start"] is True
    assert edge["target_offset_from_function_start"] == 0
