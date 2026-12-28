from scripts.extract_function_context import extract_selected_functions


def test_extracts_only_requested_functions_and_keeps_full_instruction_order():
    lines = [
        "1000: mov x22, x0",
        "1004: ldr x8, [x22, #0x60]",
        "2000: mov x22, x1",
        "2004: blr x8",
        "3000: ret",
    ]
    result = extract_selected_functions(lines, [0x1000, 0x2000, 0x3000], [0x1000, 0x2000])
    assert result["selected_function_count"] == 2
    assert result["functions"][0]["instructions"] == [
        {"address": "0x1000", "assembly": "mov x22, x0"},
        {"address": "0x1004", "assembly": "ldr x8, [x22, #0x60]"},
    ]
    assert result["functions"][1]["instructions"] == [
        {"address": "0x2000", "assembly": "mov x22, x1"},
        {"address": "0x2004", "assembly": "blr x8"},
    ]


def test_empty_selected_function_is_reported_without_fabricating_instructions():
    result = extract_selected_functions([], [0x1000], [0x1000])
    assert result["functions"] == [
        {"function_address": "0x1000", "instruction_count": 0, "instructions": []}
    ]
