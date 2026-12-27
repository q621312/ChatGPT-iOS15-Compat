from scripts.audit_bind_xrefs import scan_slot_references


def test_stripped_binary_xref_uses_nearest_lc_function_start():
    slots = {(0x1000, 0x120): [{
        "symbol": "_finance_symbol",
        "library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit",
        "segment": "__DATA_CONST",
    }]}
    lines = [
        "    2000: 90000008 adrp x8, 0x1000\n",
        "    2004: f9409109 ldr x9, [x8, #0x120]\n",
    ]
    result = scan_slot_references(lines, slots, [0x1F00, 0x2000, 0x2100])
    hit = result["hits"][0]
    assert hit["function_address"] == "0x2000"
    assert hit["function"] == "sub_2000 (LC_FUNCTION_STARTS)"

    
def test_stripped_binary_advances_to_next_function_start():
    slots = {(0x1000, 0x120): [{
        "symbol": "_finance_symbol",
        "library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit",
        "segment": "__DATA_CONST",
    }]}
    lines = [
        "    2000: 90000008 adrp x8, 0x1000\\n",
        "    2004: f9409109 ldr x9, [x8, #0x120]\\n",
        "    2100: 90000008 adrp x8, 0x1000\\n",
        "    2104: f9409109 ldr x9, [x8, #0x120]\\n",
    ]
    result = scan_slot_references(lines, slots, [0x2000, 0x2100])
    assert [hit["function_address"] for hit in result["hits"]] == ["0x2000", "0x2100"]
