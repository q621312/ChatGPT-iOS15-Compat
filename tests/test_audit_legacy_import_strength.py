import struct

from scripts.audit_legacy_import_strength import (
    parse_dylib_load_commands,
    summarize_load_commands,
    summarize_records,
)


def _dylib_command(command: int, name: str) -> bytes:
    encoded = name.encode() + b"\0"
    size = (24 + len(encoded) + 7) & ~7
    return struct.pack("<IIIIII", command, size, 24, 0, 0, 0) + encoded + bytes(size - 24 - len(encoded))


def test_distinguishes_strong_and_weak_import_records_and_bind_sites():
    imports = [
        {"library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "weak_import": False, "symbol": "_financeStrong"},
        {"library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "weak_import": True, "symbol": "_financeWeak"},
        {"library": "/System/Library/Frameworks/ActivityKit.framework/ActivityKit", "weak_import": False, "symbol": "_activityStrong"},
    ]
    sites = [
        {"library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "weak_import": False},
        {"library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "weak_import": False},
        {"library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "weak_import": True},
        {"library": "/System/Library/Frameworks/ActivityKit.framework/ActivityKit", "weak_import": False},
    ]

    result = summarize_records(imports, sites)
    finance = result["FinanceKit"]
    assert finance["missing_on_ios16_2"] is True
    assert finance["strong_import_records"] == 1
    assert finance["weak_import_records"] == 1
    assert finance["strong_bind_sites"] == 2
    assert finance["weak_bind_sites"] == 1
    assert finance["sample_strong_symbols"] == ["_financeStrong"]
    assert finance["sample_weak_symbols"] == ["_financeWeak"]


def test_load_command_strength_is_separate_from_symbol_weak_import():
    commands = [
        {"library": "FinanceKit", "command": "LC_LOAD_DYLIB", "load_strength": "strong", "install_name": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit"},
        {"library": "FinanceKit", "command": "LC_LOAD_WEAK_DYLIB", "load_strength": "weak", "install_name": "@rpath/FinanceKit.framework/FinanceKit"},
        {"library": "ActivityKit", "command": "LC_LAZY_LOAD_DYLIB", "load_strength": "deferred", "install_name": "/System/Library/Frameworks/ActivityKit.framework/ActivityKit"},
    ]
    result = summarize_load_commands(commands)
    assert result["FinanceKit"]["strong_dylib_load_commands"] == 1
    assert result["FinanceKit"]["weak_dylib_load_commands"] == 1
    assert result["ActivityKit"]["deferred_dylib_load_commands"] == 1
    assert result["FinanceKit"]["install_names"] == [
        "/System/Library/Frameworks/FinanceKit.framework/FinanceKit",
        "@rpath/FinanceKit.framework/FinanceKit",
    ]


def test_parses_real_macho_dylib_load_command_types():
    commands = b"".join([
        _dylib_command(0x0C, "/System/Library/Frameworks/FinanceKit.framework/FinanceKit"),
        _dylib_command(0x80000018, "/System/Library/Frameworks/ActivityKit.framework/ActivityKit"),
        _dylib_command(0x20, "/System/Library/Frameworks/AppIntents.framework/AppIntents"),
    ])
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 3, len(commands), 0, 0)
    parsed = parse_dylib_load_commands(header + commands)
    assert [(x["library"], x["load_strength"]) for x in parsed] == [
        ("FinanceKit", "strong"),
        ("ActivityKit", "weak"),
        ("AppIntents", "deferred"),
    ]


def test_ios15_has_additional_missing_frameworks():
    result = summarize_records(
        [{"library": "AppIntents", "weak_import": False, "symbol": "_intent"}],
        [],
    )
    assert result["AppIntents"]["missing_on_ios15"] is True
    assert result["AppIntents"]["missing_on_ios16_2"] is False


def test_ignores_unrelated_frameworks():
    result = summarize_records(
        [{"library": "UIKit", "weak_import": False, "symbol": "_UIView"}],
        [],
    )
    assert result == {}


def test_exports_complete_sorted_symbol_inventory_and_strength_overlap():
    imports = [
        {"library": "FinanceKit", "weak_import": False, "symbol": "$sFinanceStrong"},
        {"library": "FinanceKit", "weak_import": False, "symbol": "_ZOtherStrong"},
        {"library": "FinanceKit", "weak_import": True, "symbol": "$sFinanceStrong"},
        {"library": "FinanceKit", "weak_import": True, "symbol": "_weakOnly"},
    ]
    result = summarize_records(imports, [])
    finance = result["FinanceKit"]
    assert finance["strong_symbols"] == ["$sFinanceStrong", "_ZOtherStrong"]
    assert finance["weak_symbols"] == ["$sFinanceStrong", "_weakOnly"]
    assert finance["symbols_present_as_both_strong_and_weak"] == ["$sFinanceStrong"]
    assert finance["symbol_families"] == {
        "objc_runtime_or_selector": 0,
        "swift_mangled": 1,
        "c_or_other": 1,
    }


def test_exports_symbol_to_exact_bind_site_addresses_and_file_offsets():
    imports = [
        {"library": "FinanceKit", "weak_import": False, "symbol": "$sFinanceStore"},
        {"library": "FinanceKit", "weak_import": False, "symbol": "$sFinanceStore"},
        {"library": "FinanceKit", "weak_import": True, "symbol": "$sOptional"},
    ]
    sites = [
        {"library": "FinanceKit", "weak_import": False, "symbol": "$sFinanceStore",
         "vm_address": "0x10001000", "file_offset": "0x1000", "segment": "__DATA"},
        {"library": "FinanceKit", "weak_import": False, "symbol": "$sFinanceStore",
         "vm_address": "0x10001008", "file_offset": "0x1008", "segment": "__DATA"},
        {"library": "FinanceKit", "weak_import": True, "symbol": "$sOptional",
         "vm_address": "0x10001010", "file_offset": "0x1010", "segment": "__DATA"},
    ]
    finance = summarize_records(imports, sites)["FinanceKit"]
    strong = finance["symbol_bind_sites"]["$sFinanceStore"]
    assert strong["weak_import"] is False
    assert strong["bind_site_count"] == 2
    assert strong["vm_addresses"] == ["0x10001000", "0x10001008"]
    assert strong["file_offsets"] == ["0x1000", "0x1008"]
    assert strong["segments"] == ["__DATA", "__DATA"]
    weak = finance["symbol_bind_sites"]["$sOptional"]
    assert weak["weak_import"] is True
    assert weak["bind_site_count"] == 1
