from scripts.audit_direct_callers import index_direct_callers


def test_indexes_direct_bl_callers_for_target_function():
    lines = [
        "    2000: d0000000 adrp x0, 0x1000\n",
        "    2004: 9400003f bl 0x2100\n",
        "    2100: d65f03c0 ret\n",
        "    2200: 94000040 bl 0x2100\n",
    ]
    result = index_direct_callers(lines, [0x2000, 0x2100, 0x2200], [0x2100])
    assert result["instruction_count"] == 4
    assert result["direct_bl_count"] == 2
    assert result["targets"] == [{
        "target": "0x2100",
        "caller_count": 2,
        "callers": ["0x2000", "0x2200"],
    }]


def test_ignores_indirect_blr_calls():
    lines = ["    2000: d63f0000 blr x0\n"]
    result = index_direct_callers(lines, [0x2000], [0x2100])
    assert result["direct_bl_count"] == 0
    assert result["targets"][0]["caller_count"] == 0
