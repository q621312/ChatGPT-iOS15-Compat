from __future__ import annotations

import struct
import unittest

from scripts.audit_chained_imports import parse_chained_imports


def make_fixture(imports_format: int = 1) -> bytes:
    dylib_name = b"/System/Library/Frameworks/AppIntents.framework/AppIntents\0"
    dylib_size = (24 + len(dylib_name) + 7) & ~7
    dylib = struct.pack("<IIIIII", 0x0C, dylib_size, 24, 0, 0, 0)
    dylib += dylib_name + b"\0" * (dylib_size - 24 - len(dylib_name))
    symbols = b"_AppIntentPerform\0"
    if imports_format == 1:
        record = struct.pack("<I", 1)
    elif imports_format == 2:
        record = struct.pack("<Ii", 1, -7)
    else:
        record = struct.pack("<Qq", (1 << 16) | 1, 11)
    header = struct.pack("<7I", 0, 28, 28, 28 + len(record), 1,
                         imports_format, 0)
    payload = header + record + symbols
    fixups = struct.pack("<IIII", 0x80000034, 16, 0x2000, len(payload))
    commands = dylib + fixups
    macho_header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2,
                               2, len(commands), 0, 0)
    raw = bytearray(macho_header + commands)
    raw.extend(b"\0" * (0x2000 - len(raw)))
    raw.extend(payload)
    return bytes(raw)


class ChainedImportTests(unittest.TestCase):
    def test_import_format_1_resolves_library_and_symbol(self):
        result = parse_chained_imports(make_fixture(1))
        self.assertTrue(result["supported"])
        self.assertEqual(result["imports"][0]["library"],
                         "/System/Library/Frameworks/AppIntents.framework/AppIntents")
        self.assertEqual(result["imports"][0]["symbol"], "_AppIntentPerform")
        self.assertFalse(result["imports"][0]["weak_import"])

    def test_import_format_2_preserves_signed_addend(self):
        result = parse_chained_imports(make_fixture(2))
        self.assertEqual(result["imports"][0]["addend"], -7)

    def test_import_format_3_resolves_wide_ordinal_and_addend(self):
        result = parse_chained_imports(make_fixture(3))
        self.assertEqual(result["imports"][0]["addend"], 11)
        self.assertTrue(result["imports"][0]["weak_import"])

    def test_absent_chained_fixups_is_explicitly_unsupported(self):
        header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 0, 0, 0, 0)
        result = parse_chained_imports(header)
        self.assertFalse(result["supported"])
        self.assertEqual(result["imports"], [])

    def test_reserved_negative_ordinals_do_not_corrupt_high_positive_indices(self):
        from scripts.audit_chained_imports import _library_ordinal
        self.assertEqual(_library_ordinal(0x96, 8), 150)
        self.assertEqual(_library_ordinal(0xFD, 8), -3)
        self.assertEqual(_library_ordinal(0xFE, 8), -2)
        self.assertEqual(_library_ordinal(0xFF, 8), -1)
        self.assertEqual(_library_ordinal(0xFF96, 16), 65430)
        self.assertEqual(_library_ordinal(0xFFFD, 16), -3)


def make_bind_fixture() -> bytes:
    dylib_name = b"/usr/lib/libSystem.B.dylib\0"
    dylib_size = (24 + len(dylib_name) + 7) & ~7
    dylib = struct.pack("<IIIIII", 0x0C, dylib_size, 24, 0, 0, 0)
    dylib += dylib_name + b"\0" * (dylib_size - 24 - len(dylib_name))
    segment_name = b"__DATA" + b"\0" * 10
    segment = struct.pack(
        "<II16sQQQQiiII", 0x19, 72, segment_name,
        0x100000000, 0x1000, 0x1000, 0x1000, 3, 3, 0, 0
    )
    starts_in_segment = struct.pack("<IHHQIHH", 24, 0x1000, 6, 0, 0, 1, 0)
    starts = struct.pack("<II", 1, 8) + starts_in_segment
    imports = struct.pack("<I", 1)
    symbols = b"_test_symbol\0"
    payload = (
        struct.pack("<7I", 0, 28, 60, 64, 1, 1, 0)
        + starts + imports + symbols
    )
    fixups = struct.pack("<IIII", 0x80000034, 16, 0x2000, len(payload))
    commands = segment + dylib + fixups
    header = struct.pack(
        "<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 3,
        len(commands), 0, 0
    )
    raw = bytearray(header + commands)
    raw.extend(b"\0" * (0x1000 - len(raw)))
    raw.extend(struct.pack("<Q", 1 << 63))
    raw.extend(b"\0" * (0x2000 - len(raw)))
    raw.extend(payload)
    return bytes(raw)


class ChainedBindSiteTests(unittest.TestCase):
    def test_bind_site_maps_to_import_symbol_and_vm_location(self):
        from scripts.audit_chained_imports import decode_chained_bind_sites
        raw = make_bind_fixture()
        imports = parse_chained_imports(raw)["imports"]
        result = decode_chained_bind_sites(raw, imports)
        self.assertTrue(result["supported"])
        self.assertEqual(result["walked_pointer_count"], 1)
        self.assertEqual(result["bind_site_count"], 1)
        site = result["bind_sites"][0]
        self.assertEqual(site["symbol"], "_test_symbol")
        self.assertEqual(site["library"], "/usr/lib/libSystem.B.dylib")
        self.assertEqual(site["vm_address"], "0x100000000")
        self.assertEqual(site["segment"], "__DATA")
        self.assertEqual(result["invalid_import_ordinal_count"], 0)


class BindXrefScannerTests(unittest.TestCase):
    def test_maps_load_reference_to_exact_slot_across_pages(self):
        from scripts.audit_bind_xrefs import scan_slot_references
        target_a = {
            "symbol": "_observation_access", "library": "/usr/lib/swift/libswiftObservation.dylib",
            "segment": "__DATA_CONST",
        }
        target_b = {
            "symbol": "_finance_store", "library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit",
            "segment": "__DATA_CONST",
        }
        slots = {
            (0x100000000, 0x2D8): [target_a],
            (0x200000000, 0x580): [target_b],
        }
        lines = [
            "  1000: adrp x8, 1 ; 0x100000000",
            "  1004: ldr x9, [x8, #0x2d8]",
            "  1008: adrp x10, 2 ; 0x200000000",
            "  100c: ldr x11, [x10, #0x580]",
        ]
        result = scan_slot_references(lines, slots)
        self.assertEqual(result["reference_count"], 2)
        self.assertEqual(result["referenced_slot_count"], 2)
        self.assertEqual({hit["symbol"] for hit in result["hits"]},
                         {"_observation_access", "_finance_store"})

    def test_register_clobber_invalidates_page_reference(self):
        from scripts.audit_bind_xrefs import scan_slot_references
        target = {
            "symbol": "_observation_access", "library": "/usr/lib/swift/libswiftObservation.dylib",
            "segment": "__DATA_CONST",
        }
        slots = {(0x100000000, 0x2D8): [target]}
        lines = [
            "  1000: adrp x8, 1 ; 0x100000000",
            "  1004: mov x8, x0",
            "  1008: ldr x9, [x8, #0x2d8]",
        ]
        result = scan_slot_references(lines, slots)
        self.assertEqual(result["reference_count"], 0)
