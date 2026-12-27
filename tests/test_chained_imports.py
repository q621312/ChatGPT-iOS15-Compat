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
