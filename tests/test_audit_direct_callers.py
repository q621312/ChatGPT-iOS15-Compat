from scripts.audit_direct_callers import index_direct_callers


def test_indexes_direct_bl_callers_for_target_function():
    lines = [
        "    2000: d0000000 adrp x0, 0x1000",
        "    2004: 9400003f bl 0x2100",
        "    2100: d65f03c0 ret",
        "    2200: 94000040 bl 0x2100",
    ]
    result = index_direct_callers(lines, [0x2000, 0x2100, 0x2200], [0x2100])
    assert result["instruction_count"] == 4
    assert result["direct_bl_count"] == 2
    assert result["bl_mnemonic_count"] == result["direct_bl_count"]
    assert result["targets"] == [{
        "target": "0x2100",
        "caller_count": 2,
        "callers": ["0x2000", "0x2200"],
    }]


def test_ignores_indirect_blr_calls():
    result = index_direct_callers(
        ["    2000: d63f0000 blr x0"], [0x2000], [0x2100]
    )
    assert result["direct_bl_count"] == 0
    assert result["bl_mnemonic_count"] == 0
    assert result["targets"][0]["caller_count"] == 0


def test_accepts_objdump_raw_bytes_and_tab_separated_assembly():
    lines = [
        "100001000: 94000040\tbl\t0x100001100",
        "100001100: d65f03c0\tret",
    ]
    result = index_direct_callers(lines, [0x100001000, 0x100001100], [0x100001100])
    assert result["instruction_count"] == 2
    assert result["direct_bl_count"] == 1
    assert result["bl_mnemonic_count"] == 1
    assert result["bl_mnemonic_count"] == 1
    assert result["targets"][0]["callers"] == ["0x100001000"]



def test_accepts_space_separated_raw_instruction_bytes():
    lines = [
        "100001000: 94000040  bl 0x100001100",
        "100001100: d65f03c0  ret",
    ]
    result = index_direct_callers(lines, [0x100001000, 0x100001100], [0x100001100])
    assert result["instruction_count"] == 2
    assert result["direct_bl_count"] == 1
    assert result["targets"][0]["callers"] == ["0x100001000"]


def test_accepts_clean_llvm_objdump_disassembly():
    lines = [
        "100001000: bl 0x100001100",
        "100001100: ret",
    ]
    result = index_direct_callers(lines, [0x100001000, 0x100001100], [0x100001100])
    assert result["direct_bl_count"] == 1
    assert result["targets"][0]["callers"] == ["0x100001000"]



def test_reports_unattributed_bl_when_function_boundaries_are_unavailable():
    result = index_direct_callers(["100001000: bl 0x100001100"], [], [0x100001100])
    assert result["bl_mnemonic_count"] == 1
    assert result["direct_bl_count"] == 0
    assert result["unattributed_bl_count"] == 1
