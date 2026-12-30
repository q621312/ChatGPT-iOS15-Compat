import struct
import unittest

from scripts.dyld_bind_decoder import decode_bind_stream, decode_chained_imports


class ClassicBindDecoderTests(unittest.TestCase):
    def test_decodes_exact_symbol_ordinal_segment_and_weak_flag(self):
        stream = (bytes([0x11, 0x41]) + b"_sample_symbol\0"
                  + bytes([0x70, 0x10, 0x60, 0x7f, 0x90, 0x00]))
        segments = [{"name": "__DATA_CONST", "vmaddr": 0x100000000,
                     "vmsize": 0x1000, "fileoff": 0x400, "filesize": 0x800}]
        rows = decode_bind_stream(stream, segments, ["/System/Test.framework/Test"])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["symbol"], "_sample_symbol")
        self.assertEqual(row["library"], "/System/Test.framework/Test")
        self.assertTrue(row["weak_import"])
        self.assertEqual(row["addend"], -1)
        self.assertEqual(row["vm_address"], 0x100000010)
        self.assertEqual(row["file_offset"], 0x410)

    def test_repeated_bind_opcode_preserves_each_slot(self):
        stream = bytes([0x11, 0x40]) + b"_x\0" + bytes([0x70, 0x00, 0xC0, 0x02, 0x08, 0x00])
        seg = [{"name": "__DATA", "vmaddr": 0x1000, "vmsize": 0x100,
                "fileoff": 0x200, "filesize": 0x100}]
        rows = decode_bind_stream(stream, seg, ["/A"])
        self.assertEqual([r["segment_offset"] for r in rows], [0, 16])

    def test_threaded_bind_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "threaded bind opcode unsupported"):
            decode_bind_stream(bytes([0xD0]), [], [])

    def test_out_of_segment_bind_is_rejected(self):
        stream = bytes([0x40]) + b"_x\0" + bytes([0x70, 0x00, 0x80, 0x7f, 0x90])
        seg = [{"name": "__DATA", "vmaddr": 0, "vmsize": 8, "fileoff": 0, "filesize": 8}]
        with self.assertRaisesRegex(ValueError, "exceeds segment"):
            decode_bind_stream(stream, seg, [])


class ChainedImportDecoderTests(unittest.TestCase):
    def test_decodes_chained_import_and_weak_flag(self):
        symbol_pool = b"_chained_symbol\0"
        import_value = 1 | (1 << 8)  # ordinal 1, weak import, symbol offset 0
        payload = (struct.pack("<7I", 0, 28, 28, 32, 1, 1, 0)
                   + struct.pack("<I", import_value) + symbol_pool)
        rows = decode_chained_imports(payload, 0, len(payload),
                                      ["/System/Test.framework/Test"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["symbol"], "_chained_symbol")
        self.assertEqual(rows[0]["library"], "/System/Test.framework/Test")
        self.assertTrue(rows[0]["weak_import"])

    def test_unsupported_import_format_fails_closed(self):
        payload = struct.pack("<7I", 0, 28, 28, 32, 0, 99, 0) + b"\0" * 8
        with self.assertRaisesRegex(ValueError, "unsupported chained imports format"):
            decode_chained_imports(payload, 0, len(payload), [])

    def test_truncated_payload_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "truncated chained-fixups payload"):
            decode_chained_imports(b"short", 0, 5, [])


if __name__ == "__main__":
    unittest.main()


class MachOWalkerTests(unittest.TestCase):
    def test_load_commands_drive_classic_bind_inventory(self):
        from scripts.dyld_bind_decoder import inspect_macho_bytes

        segname = b"__DATA" + b"\\0" * 10
        segment = struct.pack("<II16sQQQQiiII", 0x19, 72, segname,
                              0x100000000, 0x1000, 0, 0x1000, 3, 3, 0, 0)
        dylib_name = b"/System/Test.framework/Test\\0"
        dylib_size = (24 + len(dylib_name) + 7) & ~7
        dylib = struct.pack("<IIIIII", 0x0C, dylib_size, 24, 0, 0, 0)
        dylib += dylib_name + b"\\0" * (dylib_size - 24 - len(dylib_name))
        bind = bytes([0x11, 0x40]) + b"_walker_symbol\\0" + bytes([0x70, 0, 0x90, 0])
        commands_size = len(segment) + len(dylib) + 48
        bind_offset = 32 + commands_size
        dyld = struct.pack("<12I", 0x80000022, 48, 0, 0,
                           bind_offset, len(bind), 0, 0, 0, 0, 0, 0)
        commands = segment + dylib + dyld
        header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0,
                             2, 3, len(commands), 0, 0)
        report = inspect_macho_bytes(header + commands + bind)
        self.assertEqual(report["classic_bind_count"], 1)
        row = report["classic_binds"][0]
        self.assertEqual(row["symbol"], "_walker_symbol")
        self.assertEqual(row["library"], "/System/Test.framework/Test")
        self.assertEqual(row["segment"], "__DATA")
        self.assertFalse(report["mutated"])

    def test_rejects_fat_or_big_endian_input_instead_of_guessing(self):
        from scripts.dyld_bind_decoder import inspect_macho_bytes
        with self.assertRaisesRegex(ValueError, "only thin little-endian arm64"):
            inspect_macho_bytes(b"\0" * 64)
