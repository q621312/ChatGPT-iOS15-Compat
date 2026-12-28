from scripts.join_xref_indirect import join_xrefs_and_indirect


def test_joins_bind_xrefs_to_indirect_sites_by_function_and_distance():
    xrefs = {
        "hits": [
            {
                "instruction": "0x1000",
                "function_address": "0x1000",
                "symbol": "_AppIntentsSymbol",
                "library": "/System/Library/Frameworks/AppIntents.framework/AppIntents",
                "slot_vm_address": "0x9000",
            }
        ]
    }
    indirect = {
        "targets": [
            {
                "function_address": "0x1000",
                "sites": [
                    {
                        "instruction": "0x1010",
                        "mnemonic": "blr",
                        "register": "x8",
                        "classification": "unresolved_indirect_target",
                    }
                ],
            },
            {"function_address": "0x2000", "sites": []},
        ]
    }
    result = join_xrefs_and_indirect(xrefs, indirect)
    assert result["function_count"] == 2
    assert result["functions_with_bind_xrefs"] == 1
    assert result["functions_with_indirect_sites"] == 1
    assert result["functions_with_both"] == 1
    row = result["functions"][0]
    assert row["function_address"] == "0x1000"
    assert row["bind_xref_count"] == 1
    assert row["indirect_site_count"] == 1
    assert row["indirect_sites"][0]["nearest_bind_xref"]["absolute_distance_bytes"] == 16
    assert row["indirect_sites"][0]["nearest_bind_xref"]["symbol"] == "_AppIntentsSymbol"


def test_does_not_invent_nearest_xref_for_unmatched_function():
    result = join_xrefs_and_indirect(
        {"hits": []},
        {"targets": [{"function_address": "0x3000", "sites": [
            {"instruction": "0x3004", "classification": "unresolved_indirect_target"}
        ]}]},
    )
    site = result["functions"][0]["indirect_sites"][0]
    assert site["nearest_bind_xref"] is None
