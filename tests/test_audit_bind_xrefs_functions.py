from scripts.audit_bind_xrefs import scan_slot_references


def test_bind_xref_is_assigned_to_preceding_function_label():
    slots = {(0x1000, 0x120): [{
        "symbol": "_finance_symbol",
        "library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit",
        "segment": "__DATA_CONST",
    }]}
    lines = [
        "0000000000002000 <_$s12FinanceWorkerC5startyyF>:\n",
        "    2000: 90000008 adrp x8, 0x1000\n",
        "    2004: f9409109 ldr x9, [x8, #0x120]\n",
    ]
    result = scan_slot_references(lines, slots)
    assert result["reference_count"] == 1
    hit = result["hits"][0]
    assert hit["function"] == "_$s12FinanceWorkerC5startyyF"
    assert hit["function_address"] == "0x2000"
    assert result["references_by_function"][0]["reference_count"] == 1


def test_bind_xref_without_function_label_is_explicitly_unknown():
    slots = {(0x1000, 0x120): [{
        "symbol": "_finance_symbol",
        "library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit",
        "segment": "__DATA_CONST",
    }]}
    lines = [
        "    2000: 90000008 adrp x8, 0x1000\n",
        "    2004: f9409109 ldr x9, [x8, #0x120]\n",
    ]
    result = scan_slot_references(lines, slots)
    assert result["hits"][0]["function"] is None
    assert result["hits"][0]["function_address"] is None
