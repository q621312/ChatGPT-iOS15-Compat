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
        {"instruction": "0x1000", "mnemonic": "blr", "register": "x8",
         "preceding_instructions": []},
        {"instruction": "0x1004", "mnemonic": "br", "register": "x9",
         "preceding_instructions": [{"address": "0x1000", "assembly": "blr x8"}]},
    ]
    assert result["targets"][0]["sites"][1]["preceding_instructions"] == [\n        {"address": "0x1000", "assembly": "blr x8"}\n    ]\n    assert result["targets"][1]["indirect_branch_count"] == 0


def test_handles_raw_bytes_and_unattributed_function():
    lines = [
        "1000: d63f0000  blr x0",
        "2000: d61f0000  br x0",
    ]
    result = scan_indirect_branches(lines, [0x1000, 0x2000], [0x1000])
    assert result["targets"][0]["blr_count"] == 1
    assert result["targets"][0]["br_count"] == 0
