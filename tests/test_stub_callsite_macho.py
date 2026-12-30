import struct
import unittest

from scripts.build_stub_callsite_inventory import parse_macho


def make_macho_with_one_stub_and_bl():
    # Minimal thin ARM64 Mach-O with __text -> __stubs and one indirect symbol.
    header_size = 32
    segment_size = 72 + 2 * 80
    symtab_size = 24
    dysymtab_size = 80
    sizeofcmds = segment_size + symtab_size + dysymtab_size
    text_off = header_size + sizeofcmds
    stubs_off = text_off + 4
    symoff = stubs_off + 12
    stroff = symoff + 16
    strings = b"\0_foo\0"
    indirectoff = stroff + len(strings)
    raw = bytearray(indirectoff + 4)

    # ARM64 little-endian MH_MAGIC_64 header.
    struct.pack_into("<IiiIIIII", raw, 0, 0xFEEDFACF, 0x0100000C, 0, 2,
                     3, sizeofcmds, 0, 0)

    pos = header_size
    struct.pack_into("<II", raw, pos, 0x19, segment_size)  # LC_SEGMENT_64
    raw[pos+8:pos+24] = b"__TEXT\0".ljust(16, b"\0")
    struct.pack_into("<QQQQiiII", raw, pos+24, 0x1000, 0x2000, 0,
                     len(raw), 7, 5, 2, 0)
    # __text section: one BL instruction at 0x1000 targeting stub 0x2000.
    sec = pos + 72
    raw[sec:sec+16] = b"__text\0".ljust(16, b"\0")
    raw[sec+16:sec+32] = b"__TEXT\0".ljust(16, b"\0")
    struct.pack_into("<QQIIIIIIII", raw, sec+32, 0x1000, 4, text_off,
                     2, 0, 0, 0x80000400, 0, 0, 0)
    # __stubs section with one 12-byte stub.
    sec += 80
    raw[sec:sec+16] = b"__stubs\0".ljust(16, b"\0")
    raw[sec+16:sec+32] = b"__TEXT\0".ljust(16, b"\0")
    struct.pack_into("<QQIIIIIIII", raw, sec+32, 0x2000, 12, stubs_off,
                     2, 0, 0, 0x8, 0, 12, 0)

    pos += segment_size
    struct.pack_into("<IIIIII", raw, pos, 0x2, symtab_size, symoff, 1,
                     stroff, len(strings))  # LC_SYMTAB
    pos += symtab_size
    dysym = [0] * 18
    dysym[12], dysym[13] = indirectoff, 1
    struct.pack_into("<II18I", raw, pos, 0xB, dysymtab_size, *dysym)

    # BL imm26 = (0x2000 - 0x1000) / 4 = 1024.
    struct.pack_into("<I", raw, text_off, 0x94000000 | 1024)
    # One nlist_64 symbol, string index 1, external section symbol.
    struct.pack_into("<IbbHQ", raw, symoff, 1, 0x0F, 2, 0, 0x2000)
    raw[stroff:stroff+len(strings)] = strings
    struct.pack_into("<I", raw, indirectoff, 0)
    return bytes(raw)


class MachOCallsiteTests(unittest.TestCase):
    def test_finds_bl_to_imported_symbol_stub(self):
        result = parse_macho(make_macho_with_one_stub_and_bl(), "Payload/Test")
        self.assertEqual(result["status"], "scanned_direct_bl_to_symbol_stubs")
        self.assertEqual(result["stub_count"], 1)
        self.assertEqual(result["direct_bl_instruction_count"], 1)
        self.assertEqual(result["direct_bl_call_count"], 1)
        self.assertEqual(result["matches"][0]["symbol"], "_foo")
        self.assertEqual(result["matches"][0]["caller_address"], 0x1000)

    def test_summary_only_retains_exact_symbol_counts_without_callsite_rows(self):
        result = parse_macho(
            make_macho_with_one_stub_and_bl(), "Payload/Test", summary_only=True
        )
        self.assertTrue(result["summary_only"])
        self.assertEqual(result["direct_bl_call_count"], 1)
        self.assertEqual(result["symbol_call_counts"], {"_foo": 1})
        self.assertEqual(result["symbol_stub_counts"], {"_foo": 1})
        self.assertEqual(result["matches"], [])

    def test_rejects_truncated_load_commands(self):
        raw = bytearray(make_macho_with_one_stub_and_bl())
        struct.pack_into("<I", raw, 20, 0xFFFFFFFF)
        with self.assertRaises(ValueError):
            parse_macho(bytes(raw), "Payload/Truncated")


if __name__ == "__main__":
    unittest.main()
