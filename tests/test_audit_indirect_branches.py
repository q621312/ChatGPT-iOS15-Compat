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
    assert result["targets"][0]["sites"] == [
        {
            "instruction": "0x1000",
            "mnemonic": "blr",
            "register": "x8",
            "preceding_instructions": [],
        },
        {
            "instruction": "0x1004",
            "mnemonic": "br",
            "register": "x9",
            "preceding_instructions": [
                {"address": "0x1000", "assembly": "blr x8"}
            ],
        },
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
