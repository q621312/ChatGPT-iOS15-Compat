from scripts.join_xref_callers import join_xrefs_and_callers


def test_joins_symbols_to_direct_callers_by_function_address():
    xrefs = {"references_by_function": [
        {"function_address": "0x2100", "function": "sub_2100",
         "library": "ActivityKit", "reference_count": 3,
         "symbols": ["start", "end"]},
        {"function_address": "0x2200", "function": "sub_2200",
         "library": "FinanceKit", "reference_count": 1,
         "symbols": ["transaction"]},
    ]}
    callers = {"targets": [
        {"target": "0x2100", "caller_count": 2, "callers": ["0x2000", "0x2300"]},
        {"target": "0x2200", "caller_count": 0, "callers": []},
    ]}
    result = join_xrefs_and_callers(xrefs, callers)
    assert result["xref_function_count"] == 2
    assert result["matched_caller_record_count"] == 2
    assert result["functions_with_direct_callers"] == 1
    activity = next(row for row in result["functions"] if row["library"] == "ActivityKit")
    assert activity["symbols"] == ["end", "start"]
    assert activity["caller_count"] == 2
    assert activity["callers"] == ["0x2000", "0x2300"]


def test_reports_missing_caller_records_without_inventing_edges():
    result = join_xrefs_and_callers(
        {"references_by_function": [
            {"function_address": "0x3000", "library": "AppIntents",
             "reference_count": 1, "symbols": ["Intent"]}]},
        {"targets": []},
    )
    assert result["matched_caller_record_count"] == 0
    assert result["unmatched_caller_record_count"] == 1
    assert result["functions"][0]["caller_count"] == 0
    assert result["functions"][0]["caller_record_found"] is False
