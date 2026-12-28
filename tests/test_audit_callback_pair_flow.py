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
