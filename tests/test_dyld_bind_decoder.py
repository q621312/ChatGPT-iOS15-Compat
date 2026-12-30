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

    def test_uleb_rejects_values_outside_unsigned_64_bit_range(self):
        from scripts.dyld_bind_decoder import uleb

        encoded = bytes([0x80] * 9 + [0x02])
        with self.assertRaisesRegex(ValueError, "unsigned 64-bit"):
            uleb(encoded, 0)

    def test_tolerant_mode_keeps_valid_slots_and_resumes_after_bad_segment_offset(self):
        def encode_uleb(value):
            out = bytearray()
            while value >= 0x80:
                out.append((value & 0x7f) | 0x80)
                value >>= 7
            out.append(value)
            return bytes(out)

        stream = (bytes([0x40]) + b"_retained\0"
                  + bytes([0x70]) + encode_uleb(0) + bytes([0x90])
                  + bytes([0x70]) + encode_uleb((1 << 64) + 0x30)
                  + bytes([0x90, 0x70]) + encode_uleb(0x20)
                  + bytes([0x90, 0x00]))
        segments = [{"name": "__DATA", "vmaddr": 0x1000, "vmsize": 0x100,
                     "fileoff": 0x200, "filesize": 0x100}]
        errors = []
        recovery = {}
        rows = decode_bind_stream(stream, segments, [], tolerate_invalid=True,
                                   errors_out=errors, recovery_out=recovery)
        self.assertEqual([row["segment_offset"] for row in rows], [0, 0x20])
        self.assertEqual(len(errors), 1)
        self.assertIn("unsigned 64-bit", errors[0]["error"])
        self.assertEqual(errors[0]["operand_hex"], encode_uleb((1 << 64) + 0x30).hex())
        self.assertEqual(recovery["skipped_bind_operations_after_invalid_offset"], 1)
        self.assertEqual(errors[0]["stream_offset"], 14)
        self.assertFalse(errors[0]["opcode"] is None)

    def test_uint64_bind_cursor_addition_wraps_like_dyld(self):
        def encode_uleb(value):
            out = bytearray()
            while value >= 0x80:
                out.append((value & 0x7f) | 0x80)
                value >>= 7
            out.append(value)
            return bytes(out)

        # dyld stores the cursor in uintptr_t. A large unsigned ULEB delta
        # wraps the cursor modulo 2^64; this real-IPA pattern moves 101392 to 48.
        delta = (1 << 64) - 101344
        stream = (bytes([0x40]) + b"_wrap\0"
                  + bytes([0x70, 0x00]) + encode_uleb(101392)
                  + bytes([0x80]) + encode_uleb(delta)
                  + bytes([0x90, 0x00]))
        segments = [{"name": "__DATA", "vmaddr": 0x1000, "vmsize": 0x20000,
                     "fileoff": 0x200, "filesize": 0x20000}]
        errors = []
        rows = decode_bind_stream(stream, segments, [], tolerate_invalid=True,
                                   errors_out=errors)
        self.assertEqual([row["segment_offset"] for row in rows], [48])
        self.assertEqual(errors, [])

    def test_out_of_segment_cursor_can_return_before_bind(self):
        def encode_uleb(value):
            out = bytearray()
            while value >= 0x80:
                out.append((value & 0x7f) | 0x80)
                value >>= 7
            out.append(value)
            return bytes(out)

        stream = (bytes([0x40]) + b"_back_into_range\0"
                  + bytes([0x70, 0x00]) + encode_uleb(0xF0)
                  + bytes([0x80]) + encode_uleb(0x30)
                  + bytes([0x80]) + encode_uleb((1 << 64) - 0x120)
                  + bytes([0x90, 0x00]))
        segments = [{"name": "__DATA", "vmaddr": 0x1000, "vmsize": 0x100,
                     "fileoff": 0x200, "filesize": 0x100}]
        errors = []
        rows = decode_bind_stream(stream, segments, [], tolerate_invalid=True,
                                   errors_out=errors)
        self.assertEqual([row["segment_offset"] for row in rows], [0x20])
        self.assertEqual(errors, [])

    def test_bind_outside_segment_is_rejected_at_bind_opcode(self):
        stream = (bytes([0x40]) + b"_bounded\0"
                  + bytes([0x70, 0x00, 0x90, 0x80, 0xF9, 0x01, 0x90]))
        segments = [{"name": "__DATA", "vmaddr": 0x1000, "vmsize": 0x100,
                     "fileoff": 0x200, "filesize": 0x100}]
        errors = []
        recovery = {}
        rows = decode_bind_stream(stream, segments, [], tolerate_invalid=True,
                                   errors_out=errors, recovery_out=recovery)
        self.assertEqual([row["segment_offset"] for row in rows], [0])
        self.assertEqual(len(errors), 1)
        self.assertIn("bind exceeds segment", errors[0]["error"])
        self.assertEqual(recovery["skipped_bind_operations_after_invalid_offset"], 0)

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

        segname = b"__DATA" + b"\0" * 10
        segment = struct.pack("<II16sQQQQiiII", 0x19, 72, segname,
                              0x100000000, 0x1000, 0, 0x1000, 3, 3, 0, 0)
        dylib_name = b"/System/Test.framework/Test\0"
        dylib_size = (24 + len(dylib_name) + 7) & ~7
        dylib = struct.pack("<IIIIII", 0x0C, dylib_size, 24, 0, 0, 0)
        dylib += dylib_name + b"\0" * (dylib_size - 24 - len(dylib_name))
        bind = bytes([0x11, 0x40]) + b"_walker_symbol\0" + bytes([0x70, 0, 0x90, 0])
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

    def test_invalid_classic_bind_stream_does_not_discard_macho_inventory(self):
        from scripts.dyld_bind_decoder import inspect_macho_bytes

        segname = b"__DATA" + b"\0" * 10
        segment = struct.pack("<II16sQQQQiiII", 0x19, 72, segname,
                              0x100000000, 8, 0, 8, 3, 3, 0, 0)
        dylib_name = b"/System/Test.framework/Test\0"
        dylib_size = (24 + len(dylib_name) + 7) & ~7
        dylib = struct.pack("<IIIIII", 0x0C, dylib_size, 24, 0, 0, 0)
        dylib += dylib_name + b"\0" * (dylib_size - 24 - len(dylib_name))
        bind = bytes([0x40]) + b"_out_of_range\0" + bytes([0x70, 8, 0x90, 0])
        commands_size = len(segment) + len(dylib) + 48
        bind_offset = 32 + commands_size
        dyld = struct.pack("<12I", 0x80000022, 48, 0, 0,
                           bind_offset, len(bind), 0, 0, 0, 0, 0, 0)
        commands = segment + dylib + dyld
        header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0,
                             2, 3, len(commands), 0, 0)

        report = inspect_macho_bytes(header + commands + bind)
        self.assertEqual(report["classic_bind_count"], 0)
        self.assertEqual(len(report["classic_bind_errors"]), 1)
        self.assertIn("bind exceeds segment", report["classic_bind_errors"][0]["error"])
        self.assertFalse(report["mutated"])



    def test_inspect_macho_integrates_chained_bind_and_rebase_slots(self):
        from scripts.dyld_bind_decoder import inspect_macho_bytes

        raw = bytearray(0x1400)
        struct.pack_into("<Q", raw, 0x200, (1 << 63) | (2 << 51))
        struct.pack_into("<Q", raw, 0x208, 0x1234)
        starts_image = struct.pack("<I3I", 3, 0, 16, 0)
        starts_segment = (struct.pack("<IHHQIH", 24, 0x1000, 2,
                                      0x200, 0, 1) + struct.pack("<H", 0))
        imports_offset = 28 + len(starts_image) + len(starts_segment)
        symbols_offset = imports_offset + 4
        fixups = (struct.pack("<7I", 0, 28, imports_offset, symbols_offset,
                              1, 1, 0)
                  + starts_image + starts_segment
                  + struct.pack("<I", 1) + b"_integrated_symbol\0")
        raw[0x1200:0x1200 + len(fixups)] = fixups

        specs = [
            (b"__TEXT", 0x100000000, 0x200, 0, 0x200),
            (b"__DATA", 0x100000200, 0x1000, 0x200, 0x1000),
            (b"__LINKEDIT", 0x100001200, 0x200, 0x1200, 0x200),
        ]
        segments = []
        for name, vmaddr, vmsize, fileoff, filesize in specs:
            segname = name + b"\0" * (16 - len(name))
            segments.append(struct.pack("<II16sQQQQiiII", 0x19, 72, segname,
                                         vmaddr, vmsize, fileoff, filesize,
                                         3, 3, 0, 0))
        dylib_name = b"/System/Test.framework/Test\0"
        dylib_size = (24 + len(dylib_name) + 7) & ~7
        dylib = struct.pack("<IIIIII", 0x0C, dylib_size, 24, 0, 0, 0)
        dylib += dylib_name + b"\0" * (dylib_size - 24 - len(dylib_name))
        chained_cmd = struct.pack("<IIII", 0x80000034, 16, 0x1200, len(fixups))
        commands = b"".join(segments) + dylib + chained_cmd
        header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0,
                             2, 5, len(commands), 0, 0)
        raw[:32] = header
        raw[32:32 + len(commands)] = commands

        report = inspect_macho_bytes(bytes(raw))
        self.assertEqual(report["chained_import_count"], 1)
        self.assertEqual(report["chained_bind_slot_count"], 1)
        self.assertEqual(report["chained_rebase_slot_count"], 1)
        self.assertEqual(report["fixup_slot_count"], 2)
        self.assertEqual([row["slot_kind"] for row in report["fixup_slots"]],
                         ["bind", "rebase"])
        self.assertEqual(report["fixup_slots"][0]["symbol"], "_integrated_symbol")
        self.assertEqual(report["fixup_slots"][0]["file_offset"], "0x200")
        self.assertEqual(report["fixup_slots"][1]["file_offset"], "0x208")
        self.assertEqual(report["duplicate_slot_count"], 0)
        self.assertFalse(report["mutated"])




class ChainedPointerWalkTests(unittest.TestCase):
    def _fixture(self, pointer_format=2, second_pointer=False, multi_start=False):
        from scripts.dyld_bind_decoder import walk_chained_pointer_slots

        raw = bytearray(0x1400)
        # A 64-bit bind at __DATA+0, optionally followed by another bind at +8.
        if pointer_format in (1, 9, 12):
            first = (1 << 62) | ((1 << 63) if pointer_format == 1 else 0)
            if second_pointer:
                first |= (1 << 51)
            next_word = 1 << 62
        else:
            first = (1 << 63) | ((2 << 51) if second_pointer else 0)
            next_word = 1 << 63
        struct.pack_into("<Q", raw, 0x200, first)
        if second_pointer or multi_start:
            struct.pack_into("<Q", raw, 0x208, next_word)

        # starts_in_image: three LC_SEGMENT_64 entries; only __DATA has starts.
        starts_image = struct.pack("<I3I", 3, 0, 16, 0)
        if multi_start:
            starts_segment = (struct.pack("<IHHQIH", 28, 0x1000, pointer_format,
                                          0x200, 0, 1)
                              + struct.pack("<3H", 0x8001, 0, 0x8008))
        else:
            starts_segment = struct.pack("<IHHQIH", 24, 0x1000, pointer_format,
                                         0x200, 0, 1) + struct.pack("<H", 0)
        imports_offset = 28 + len(starts_image) + len(starts_segment)
        symbols_offset = imports_offset + 4
        fixups = (struct.pack("<7I", 0, 28, imports_offset, symbols_offset,
                              1, 1, 0)
                  + starts_image + starts_segment
                  + struct.pack("<I", 1) + b"_chained_slot_symbol\0")
        raw[0x1200:0x1200 + len(fixups)] = fixups
        segments = [
            {"name": "__TEXT", "vmaddr": 0x100000000, "vmsize": 0x200,
             "fileoff": 0, "filesize": 0x200},
            {"name": "__DATA", "vmaddr": 0x100000200, "vmsize": 0x1000,
             "fileoff": 0x200, "filesize": 0x1000},
            {"name": "__LINKEDIT", "vmaddr": 0x100001200, "vmsize": 0x200,
             "fileoff": 0x1200, "filesize": 0x200},
        ]
        return bytes(raw), fixups, segments, walk_chained_pointer_slots

    def test_maps_chained_bind_import_to_real_file_and_vm_slots(self):
        raw, fixups, segments, walk = self._fixture(second_pointer=True)
        report = walk(raw, 0x1200, len(fixups), segments, ["/System/Test.framework/Test"])
        self.assertEqual(report["chain_pointer_count"], 2)
        self.assertEqual(report["bind_slot_count"], 2)
        self.assertEqual([slot["file_offset"] for slot in report["bind_slots"]],
                         ["0x200", "0x208"])
        self.assertEqual(report["bind_slots"][0]["vm_address"], "0x100000200")
        self.assertEqual(report["bind_slots"][1]["symbol"], "_chained_slot_symbol")
        self.assertEqual(report["bind_slots"][0]["library"],
                         "/System/Test.framework/Test")

    def test_arm64e_authenticated_bind_is_mapped(self):
        raw, fixups, segments, walk = self._fixture(pointer_format=1)
        report = walk(raw, 0x1200, len(fixups), segments, ["/System/Test.framework/Test"])
        self.assertEqual(report["bind_slot_count"], 1)
        slot = report["bind_slots"][0]
        self.assertTrue(slot["authenticated"])
        self.assertEqual(slot["pointer_addend"], 0)

    def test_arm64e_unauthenticated_rebase_decodes_vm_address(self):
        raw, fixups, segments, walk = self._fixture(pointer_format=1)
        mutable = bytearray(raw)
        target = 0x123456789AB
        pointer = (target & ((1 << 43) - 1)) | (((target >> 56) & 0xFF) << 43)
        struct.pack_into("<Q", mutable, 0x200, pointer)
        report = walk(bytes(mutable), 0x1200, len(fixups), segments,
                      ["/System/Test.framework/Test"])
        self.assertEqual(report["bind_slot_count"], 0)
        self.assertEqual(report["rebase_slot_count"], 1)
        self.assertEqual(report["rebase_slots"][0]["target_value"], hex(target))
        self.assertEqual(report["rebase_slots"][0]["target_kind"], "preferred_vm_address")

    def test_arm64e_authenticated_rebase_preserves_auth_metadata(self):
        raw, fixups, segments, walk = self._fixture(pointer_format=9)
        mutable = bytearray(raw)
        target_offset = 0x12345678
        diversity = 0xCAFE
        addr_div = 1
        key = 1
        pointer = ((1 << 63) | (target_offset & 0xFFFFFFFF)
                   | (diversity << 32) | (addr_div << 48) | (key << 49))
        struct.pack_into("<Q", mutable, 0x200, pointer)
        report = walk(bytes(mutable), 0x1200, len(fixups), segments,
                      ["/System/Test.framework/Test"])
        slot = report["rebase_slots"][0]
        self.assertTrue(slot["authenticated"])
        self.assertEqual(slot["target_value"], hex(target_offset))
        self.assertEqual(slot["auth_diversity"], diversity)
        self.assertTrue(slot["auth_addr_div"])
        self.assertEqual(slot["auth_key"], key)

    def test_ptr64_offset_rebase_is_reported_as_image_offset(self):
        raw, fixups, segments, walk = self._fixture(pointer_format=6)
        mutable = bytearray(raw)
        target = 0x123456789
        pointer = target
        struct.pack_into("<Q", mutable, 0x200, pointer)
        report = walk(bytes(mutable), 0x1200, len(fixups), segments,
                      ["/System/Test.framework/Test"])
        slot = report["rebase_slots"][0]
        self.assertEqual(slot["target_value"], hex(target))
        self.assertEqual(slot["target_kind"], "image_vm_offset")

    def test_arm64e_authenticated_bind_preserves_pac_signing_metadata(self):
        raw, fixups, segments, walk = self._fixture(pointer_format=1)
        mutable = bytearray(raw)
        diversity = 0xA1B2
        addr_div = 1
        key = 2
        pointer = ((1 << 63) | (1 << 62) | (diversity << 32)
                   | (addr_div << 48) | (key << 49))
        struct.pack_into("<Q", mutable, 0x200, pointer)
        report = walk(bytes(mutable), 0x1200, len(fixups), segments,
                      ["/System/Test.framework/Test"])
        slot = report["bind_slots"][0]
        self.assertTrue(slot["authenticated"])
        self.assertEqual(slot["auth_diversity"], diversity)
        self.assertTrue(slot["auth_addr_div"])
        self.assertEqual(slot["auth_key"], key)

    def test_arm64e_non_authenticated_addend_is_sign_extended(self):
        raw, fixups, segments, walk = self._fixture(pointer_format=9)
        pointer = (1 << 62) | (0x7FFFF << 32)
        mutable = bytearray(raw)
        struct.pack_into("<Q", mutable, 0x200, pointer)
        report = walk(bytes(mutable), 0x1200, len(fixups), segments,
                      ["/System/Test.framework/Test"])
        self.assertFalse(report["bind_slots"][0]["authenticated"])
        self.assertEqual(report["bind_slots"][0]["pointer_addend"], -1)

    def test_arm64e_userland24_bind_uses_24_bit_import_ordinal(self):
        raw, fixups, segments, walk = self._fixture(pointer_format=12)
        mutable = bytearray(raw)
        struct.pack_into("<Q", mutable, 0x200, (1 << 62) | 0)
        report = walk(bytes(mutable), 0x1200, len(fixups), segments,
                      ["/System/Test.framework/Test"])
        self.assertEqual(report["bind_slots"][0]["pointer_format"], 12)
        self.assertEqual(report["bind_slots"][0]["import_index"], 0)

    def test_multi_start_overflow_entries_map_each_chain_start(self):
        raw, fixups, segments, walk = self._fixture(multi_start=True)
        report = walk(raw, 0x1200, len(fixups), segments, ["/System/Test.framework/Test"])
        self.assertEqual(report["chain_pointer_count"], 2)
        self.assertEqual([slot["file_offset"] for slot in report["bind_slots"]],
                         ["0x200", "0x208"])
