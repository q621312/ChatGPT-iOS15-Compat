#!/usr/bin/env python3
"""Synthetic Mach-O parser tests; no proprietary IPA is required."""
from __future__ import annotations

import struct
import unittest

from scripts.inspect_macho import (
    FAT_MAGIC,
    LC_BUILD_VERSION,
    LC_LOAD_DYLIB,
    MH_MAGIC_64,
    parse_macho,
    parse_thin,
    packed_version,
)


def thin_macho(*, endian: str = "<", platform: int = 2, minimum: int = 0x00100000) -> bytes:
    """Build a minimal 64-bit Mach-O with build-version and dylib commands."""
    dylib_name = b"/System/Library/Frameworks/AppIntents.framework/AppIntents\0"
    dylib_size = (24 + len(dylib_name) + 7) & ~7
    build = struct.pack(endian + "IIIIII", LC_BUILD_VERSION, 24, platform, minimum, 0x001B0000, 0)
    dylib = struct.pack(endian + "IIIIII", LC_LOAD_DYLIB, dylib_size, 24, 0, 0, 0)
    dylib += dylib_name + b"\0" * (dylib_size - 24 - len(dylib_name))
    commands = build + dylib
    magic = MH_MAGIC_64
    header = struct.pack(
        endian + "IiiIIIII",
        magic, 0x0100000C, 0, 2, 2, len(commands), 0, 0
    )
    return header + commands


class MachOParserTests(unittest.TestCase):
    def test_packed_version(self) -> None:
        self.assertEqual(packed_version(0x00100203), "16.2.3")

    def test_thin_little_endian_build_version_and_dependency(self) -> None:
        parsed = parse_thin(thin_macho())
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["platform"], "iOS")
        self.assertEqual(parsed["min_os"], "16.0.0")
        self.assertEqual(parsed["dylibs"], [{
            "name": "/System/Library/Frameworks/AppIntents.framework/AppIntents",
            "kind": "strong",
        }])

    def test_thin_big_endian_header(self) -> None:
        parsed = parse_thin(thin_macho(endian=">"))
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["cpu_type"], 0x0100000C)
        self.assertEqual(parsed["platform"], "iOS")

    def test_non_macho_is_ignored(self) -> None:
        self.assertIsNone(parse_thin(b"not a Mach-O image"))
        self.assertEqual(parse_macho(b"not a Mach-O image"), [])

    def test_fat_container_extracts_thin_slice(self) -> None:
        thin = thin_macho()
        offset = 8 + 20
        fat_header = struct.pack(">II", FAT_MAGIC, 1)
        arch = struct.pack(">iiIII", 0x0100000C, 0, offset, len(thin), 0)
        parsed = parse_macho(fat_header + arch + thin)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["platform"], "iOS")
        self.assertEqual(parsed[0]["dylibs"][0]["kind"], "strong")


class DisassemblyHeaderTests(unittest.TestCase):
    def test_real_function_header_is_recognized(self) -> None:
        from scripts.trace_release_startup import parse_disassembly_header
        self.assertEqual(
            parse_disassembly_header("## 0x9bfe1a0 (function=0x9bfe190, size=128)"),
            "0x9bfe1a0",
        )

    def test_fallback_window_header_is_recognized(self) -> None:
        from scripts.trace_release_startup import parse_disassembly_header
        self.assertEqual(
            parse_disassembly_header("## 0x9bfe1a0 (window=0x9bfe1a0, size=256)"),
            "0x9bfe1a0",
        )

    def test_missing_function_diagnostic_is_not_a_header(self) -> None:
        from scripts.trace_release_startup import parse_disassembly_header
        self.assertIsNone(
            parse_disassembly_header("## 0x9bfe1a0: no containing LC_FUNCTION_STARTS function")
        )


class GlobalSlotReferenceTests(unittest.TestCase):
    def test_exact_global_slot_read_is_found(self) -> None:
        from scripts.trace_release_startup import find_global_slot_references

        lines = [
            "  9aeb67c: adrp x8, 14543 ; 0xd3ba000",
            "  9aeb680: ldr x8, [x8, #0x470]",
            "  9aeb684: blr x8",
        ]
        count, hits = find_global_slot_references(lines, "d3ba000", "0x470")
        self.assertEqual(count, 3)
        self.assertEqual(hits, [("0x9aeb680", "ldr x8, [x8, #0x470]")])

    def test_different_register_does_not_match(self) -> None:
        from scripts.trace_release_startup import find_global_slot_references

        lines = [
            "  1000: adrp x8, 14543 ; 0xd3ba000",
            "  1004: ldr x9, [x9, #0x470]",
        ]
        _, hits = find_global_slot_references(lines, "d3ba000", "0x470")
        self.assertEqual(hits, [])

    def test_unrelated_page_and_stack_offset_do_not_match(self) -> None:
        from scripts.trace_release_startup import find_global_slot_references

        lines = [
            "  2000: adrp x8, 14543 ; 0xd3bc000",
            "  2004: ldr x8, [x8, #0x470]",
            "  2008: str x8, [sp, #0x470]",
        ]
        _, hits = find_global_slot_references(lines, "d3ba000", "0x470")
        self.assertEqual(hits, [])

    def test_register_overwrite_invalidates_pending_adrp(self) -> None:
        from scripts.trace_release_startup import find_global_slot_references

        lines = [
            "  4000: adrp x8, 14543 ; 0xd3ba000",
            "  4004: mov x8, x0",
            "  4008: ldr x8, [x8, #0x470]",
        ]
        _, hits = find_global_slot_references(lines, "d3ba000", "0x470")
        self.assertEqual(hits, [])

    def test_call_invalidates_caller_saved_adrp_base(self) -> None:
        from scripts.trace_release_startup import find_global_slot_references

        lines = [
            "  5000: adrp x8, 14543 ; 0xd3ba000",
            "  5004: bl 0x1234",
            "  5008: ldr x8, [x8, #0x470]",
        ]
        _, hits = find_global_slot_references(lines, "d3ba000", "0x470")
        self.assertEqual(hits, [])

    def test_unrelated_register_write_preserves_adrp_base(self) -> None:
        from scripts.trace_release_startup import find_global_slot_references

        lines = [
            "  6000: adrp x8, 14543 ; 0xd3ba000",
            "  6004: mov x9, x0",
            "  6008: ldr x8, [x8, #0x470]",
        ]
        _, hits = find_global_slot_references(lines, "d3ba000", "0x470")
        self.assertEqual(hits, [("0x6008", "ldr x8, [x8, #0x470]")])

    def test_llvm_objdump_tab_separated_fields(self) -> None:
        from scripts.trace_release_startup import find_global_slot_references

        lines = [
            "  9aeb67c: 68 c6 01 f0\tadrp\tx8, 14543 ; 0xd3ba000",
            "  9aeb680: 08 39 42 f9\tldr\tx8, [x8, #0x470]",
        ]
        _, hits = find_global_slot_references(lines, "d3ba000", "0x470")
        self.assertEqual(hits, [("0x9aeb680", "ldr x8, [x8, #0x470]")])

    def test_global_slot_access_summary_counts_reads_and_writes(self) -> None:
        from scripts.trace_release_startup import summarize_global_slot_hits

        hits = [
            ("0x1000", "ldr x8, [x8, #0x470]"),
            ("0x1004", "ldur x9, [x9, #0x470]"),
            ("0x1008", "str x10, [x10, #0x470]"),
            ("0x100c", "stur x11, [x11, #0x470]"),
        ]
        self.assertEqual(summarize_global_slot_hits(hits), (2, 2, 0))

    def test_vm_address_lookup_reports_section_bytes_and_chained_fixups(self) -> None:
        import tempfile
        from pathlib import Path
        from scripts.trace_release_startup import inspect_vm_address

        vmaddr = 0x100000000
        segment_name = b"__DATA_CONST" + b"\0" * 4
        section_name = b"__const" + b"\0" * 9
        segment = struct.pack(
            "<II16sQQQQiiII", 0x19, 152, segment_name,
            vmaddr, 0x1000, 0x1000, 0x1000, 3, 3, 1, 0
        )
        section = struct.pack(
            "<16s16sQQIIIIIIII", section_name, segment_name,
            vmaddr, 0x100, 0x1000, 3, 0, 0, 0, 0, 0, 0
        )
        fixups = struct.pack("<IIII", 0x80000034, 16, 0, 0)
        commands = segment + section + fixups
        header = struct.pack(
            "<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 2,
            len(commands), 0, 0
        )
        raw = bytearray(header + commands)
        raw.extend(b"\0" * (0x1000 - len(raw)))
        raw.extend(struct.pack("<Q", 0x123456789ABCDEF0))
        raw.extend(b"\0" * (0x2000 - len(raw)))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "fixture.macho"
            path.write_bytes(raw)
            result = inspect_vm_address(path, vmaddr)
        self.assertTrue(result["mapped"])
        self.assertEqual(result["segment"], "__DATA_CONST")
        self.assertEqual(result["section"], "__const")
        self.assertEqual(result["raw_u64"], "0x123456789abcdef0")
        self.assertTrue(result["has_chained_fixups"])

    def test_bind_info_filter_matches_exact_segment_and_offset(self) -> None:
        from scripts.trace_release_startup import select_bind_info_lines

        lines = [
            "Bind table:",
            "__DATA_CONST __got 0x470 pointer 0 libSystem _target_symbol",
            "__DATA_CONST __got 0x478 pointer 0 libSystem _other_symbol",
            "__DATA_CONST __got 0x1470 pointer 0 libSystem _substring_false_positive",
            "__DATA __data 0x470 pointer 0 libSystem _wrong_segment",
        ]
        preview, matches = select_bind_info_lines(
            lines, "__DATA_CONST", "0x470", "0xd3ba470"
        )
        self.assertEqual(len(preview), 5)
        self.assertEqual(matches, [
            "__DATA_CONST __got 0x470 pointer 0 libSystem _target_symbol"
        ])

    def test_chained_fixup_resolves_import_name_and_dylib(self) -> None:
        import tempfile
        from pathlib import Path
        from scripts.trace_release_startup import inspect_chained_fixup

        vmaddr = 0x100000000
        segment_name = b"__DATA_CONST" + b"\0" * 4
        section_name = b"__got" + b"\0" * 11
        segment = struct.pack(
            "<II16sQQQQiiII", 0x19, 152, segment_name,
            vmaddr, 0x1000, 0x1000, 0x1000, 3, 3, 1, 0
        )
        section = struct.pack(
            "<16s16sQQIIIIIIII", section_name, segment_name,
            vmaddr, 0x100, 0x1000, 3, 0, 0, 0, 0, 0, 0
        )
        dylib_name = b"/usr/lib/libSystem.B.dylib\0"
        dylib_size = (24 + len(dylib_name) + 7) & ~7
        dylib = struct.pack("<IIIIII", 0x0C, dylib_size, 24, 0, 0, 0)
        dylib += dylib_name + b"\0" * (dylib_size - 24 - len(dylib_name))

        symbols = b"_target_symbol\0"
        fixup_payload = (
            struct.pack("<7I", 0, 28, 60, 64, 1, 1, 0)
            + struct.pack("<II", 1, 8)
            + struct.pack("<IHHQIHH", 24, 0x1000, 2, 0, 0, 1, 0x100)
            + struct.pack("<I", 1)
            + symbols
        )
        fixups_command = struct.pack(
            "<IIII", 0x80000034, 16, 0x2000, len(fixup_payload)
        )
        commands = segment + section + dylib + fixups_command
        header = struct.pack(
            "<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 3,
            len(commands), 0, 0
        )
        raw = bytearray(header + commands)
        raw.extend(b"\0" * (0x1100 - len(raw)))
        raw.extend(struct.pack("<Q", 1 << 63))
        raw.extend(b"\0" * (0x2000 - len(raw)))
        raw.extend(fixup_payload)

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "chained.macho"
            path.write_bytes(raw)
            result = inspect_chained_fixup(path, vmaddr + 0x100)

        self.assertTrue(result["found"])
        self.assertTrue(result["bind"])
        self.assertEqual(result["pointer_format_name"], "DYLD_CHAINED_PTR_64")
        self.assertEqual(result["import_ordinal"], 0)
        self.assertEqual(result["symbol"], "_target_symbol")
        self.assertEqual(result["library"], "/usr/lib/libSystem.B.dylib")
        self.assertFalse(result["weak_import"])

    def test_chained_fixup_multi_start_uses_combined_page_start_array(self) -> None:
        import tempfile
        from pathlib import Path
        from scripts.trace_release_startup import inspect_chained_fixup

        vmaddr = 0x100000000
        segment_name = b"__DATA_CONST" + b"\0" * 4
        section_name = b"__got" + b"\0" * 11
        segment = struct.pack(
            "<II16sQQQQiiII", 0x19, 152, segment_name,
            vmaddr, 0x1000, 0x1000, 0x1000, 3, 3, 1, 0
        )
        section = struct.pack(
            "<16s16sQQIIIIIIII", section_name, segment_name,
            vmaddr, 0x108, 0x1000, 3, 0, 0, 0, 0, 0, 0
        )
        symbols = b"_multi_symbol\0"
        starts_segment = struct.pack(
            "<IHHQIHHH", 26, 0x1000, 2, 0, 0, 1, 0x8001, 0x8100
        )
        fixup_payload = (
            struct.pack("<7I", 0, 28, 62, 66, 1, 1, 0)
            + struct.pack("<II", 1, 8)
            + starts_segment
            + struct.pack("<I", 1)
            + symbols
        )
        fixups_command = struct.pack(
            "<IIII", 0x80000034, 16, 0x2000, len(fixup_payload)
        )
        commands = segment + section + fixups_command
        header = struct.pack(
            "<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 2,
            len(commands), 0, 0
        )
        raw = bytearray(header + commands)
        raw.extend(b"\0" * (0x1100 - len(raw)))
        # The chain begins at page offset 0x100 and advances 8 bytes
        # (two 4-byte stride units) to the target slot at 0x108.
        raw.extend(struct.pack("<Q", 2 << 51))
        raw.extend(struct.pack("<Q", 1 << 63))
        raw.extend(b"\0" * (0x2000 - len(raw)))
        raw.extend(fixup_payload)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "multi.macho"
            path.write_bytes(raw)
            result = inspect_chained_fixup(path, vmaddr + 0x108)
        self.assertTrue(result["found"])
        self.assertEqual(result["symbol"], "_multi_symbol")

    def test_arm64e_chained_pointer_uses_eight_byte_next_stride(self) -> None:
        import tempfile
        from pathlib import Path
        from scripts.trace_release_startup import inspect_chained_fixup

        vmaddr = 0x100000000
        segment_name = b"__DATA_CONST" + b"\0" * 4
        section_name = b"__got" + b"\0" * 11
        segment = struct.pack(
            "<II16sQQQQiiII", 0x19, 152, segment_name,
            vmaddr, 0x1000, 0x1000, 0x1000, 3, 3, 1, 0
        )
        section = struct.pack(
            "<16s16sQQIIIIIIII", section_name, segment_name,
            vmaddr, 0x108, 0x1000, 3, 0, 0, 0, 0, 0, 0
        )
        symbols = b"_arm64e_symbol\0"
        starts_segment = struct.pack(
            "<IHHQIHH", 24, 0x1000, 9, 0, 0, 1, 0x100
        )
        fixup_payload = (
            struct.pack("<7I", 0, 28, 60, 64, 1, 1, 0)
            + struct.pack("<II", 1, 8)
            + starts_segment
            + struct.pack("<I", 1)
            + symbols
        )
        fixups_command = struct.pack(
            "<IIII", 0x80000034, 16, 0x2000, len(fixup_payload)
        )
        commands = segment + section + fixups_command
        header = struct.pack(
            "<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 2,
            len(commands), 0, 0
        )
        raw = bytearray(header + commands)
        raw.extend(b"\0" * (0x1100 - len(raw)))
        raw.extend(struct.pack("<Q", 1 << 51))
        raw.extend(struct.pack("<Q", 1 << 62))
        raw.extend(b"\0" * (0x2000 - len(raw)))
        raw.extend(fixup_payload)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "arm64e.macho"
            path.write_bytes(raw)
            result = inspect_chained_fixup(path, vmaddr + 0x108)
        self.assertTrue(result["found"])
        self.assertEqual(result["pointer_format_name"], "DYLD_CHAINED_PTR_ARM64E_USERLAND")
        self.assertEqual(result["symbol"], "_arm64e_symbol")

    def test_reference_must_be_near_adrp(self) -> None:
        from scripts.trace_release_startup import find_global_slot_references

        lines = [
            "  3000: adrp x8, 14543 ; 0xd3ba000",
            "  3004: nop",
            "  3008: nop",
            "  300c: nop",
            "  3010: nop",
            "  3014: nop",
            "  3018: ldr x8, [x8, #0x470]",
        ]
        _, hits = find_global_slot_references(lines, "d3ba000", "0x470")
        self.assertEqual(hits, [])



class ChainedRebaseTests(unittest.TestCase):
    def test_64_offset_rebase_is_relative_to_image_base(self) -> None:
        from scripts.trace_release_startup import chained_rebase_target

        pointer = 0x01000000B6186FC
        self.assertEqual(
            chained_rebase_target(pointer, 6, 0x100000000),
            0x10B6186FC,
        )

    def test_plain_64_rebase_preserves_high8(self) -> None:
        from scripts.trace_release_startup import chained_rebase_target

        pointer = (0x12 << 36) | 0x123456789
        self.assertEqual(
            chained_rebase_target(pointer, 2, 0x100000000),
            (0x12 << 56) | 0x123456789,
        )

    def test_unsupported_rebase_format_is_not_guessed(self) -> None:
        from scripts.trace_release_startup import chained_rebase_target

        self.assertIsNone(chained_rebase_target(0x1234, 9, 0x100000000))



class MultiGlobalSlotReferenceTests(unittest.TestCase):
    def test_multiple_selector_slots_are_scanned_in_one_stream(self) -> None:
        from scripts.trace_release_startup import find_global_slot_references_many

        lines = [
            "  1000: adrp x8, 14857 ; 0xd607000",
            "  1004: ldr x1, [x8, #0x4c8]",
            "  1008: adrp x9, 14857 ; 0xd607000",
            "  100c: ldr x1, [x9, #0x4d0]",
            "  1010: adrp x10, 14857 ; 0xd607000",
            "  1014: ldr x1, [x10, #0x4d8]",
        ]
        count, hits = find_global_slot_references_many(
            lines, "d607000", ["0x4c8", "0x4d0", "0x4d8"]
        )
        self.assertEqual(count, 6)
        self.assertEqual(hits["0x4c8"], [("0x1004", "ldr x1, [x8, #0x4c8]")])
        self.assertEqual(hits["0x4d0"], [("0x100c", "ldr x1, [x9, #0x4d0]")])
        self.assertEqual(hits["0x4d8"], [("0x1014", "ldr x1, [x10, #0x4d8]")])

    def test_multiple_slot_scan_rejects_register_clobber(self) -> None:
        from scripts.trace_release_startup import find_global_slot_references_many

        lines = [
            "  2000: adrp x8, 14857 ; 0xd607000",
            "  2004: mov x8, x0",
            "  2008: ldr x1, [x8, #0x4c8]",
        ]
        _, hits = find_global_slot_references_many(lines, "d607000", ["0x4c8"])
        self.assertEqual(hits["0x4c8"], [])


if __name__ == "__main__":
    unittest.main()

class CompatibilityLoaderGraphTests(unittest.TestCase):
    def test_target_specific_required_dependencies_and_embedded_edges(self) -> None:
        from scripts.compat_loader_graph import build_graph

        report = {
            "bundle": "com.openai.chat", "version": "1.0", "build": "1",
            "plist_minimum_os": "18.0",
            "binaries": [
                {"path": "Payload/ChatGPT.app/ChatGPT", "slices": [{
                    "platform": "iOS", "min_os": "18.0", "sdk": "27.2",
                    "dylibs": [
                        {"name": "/System/Library/Frameworks/AppIntents.framework/AppIntents", "kind": "strong"},
                        {"name": "@rpath/ChatGPT.framework/ChatGPT", "kind": "strong"},
                        {"name": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "kind": "weak"},
                    ],
                }]},
                {"path": "Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT", "slices": [{
                    "platform": "iOS", "min_os": "18.0", "sdk": "27.2",
                    "dylibs": [
                        {"name": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "kind": "strong"},
                        {"name": "/usr/lib/swift/libswiftObservation.dylib", "kind": "strong"},
                    ],
                }]},
                {"path": "Payload/ChatGPT.app/Watch/Watch.app/Watch", "slices": [{
                    "platform": "watchOS", "min_os": "26.0", "sdk": "27.2",
                    "dylibs": [{"name": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "kind": "strong"}],
                }]},
            ],
        }
        graph = build_graph(report)
        ios15 = graph["target_summaries"]["iOS 15.0"]
        ios162 = graph["target_summaries"]["iOS 16.2"]
        self.assertEqual(ios15["affected_ios_binary_count"], 2)
        self.assertEqual(ios162["affected_ios_binary_count"], 1)
        self.assertEqual(
            [x["dependency"].rsplit("/", 1)[-1]
             for x in ios15["main_executable_direct_risks"]],
            ["AppIntents"],
        )
        self.assertEqual(
            [x["dependency"].rsplit("/", 1)[-1]
             for x in ios162["core_framework_direct_risks"]],
            ["FinanceKit", "libswiftObservation.dylib"],
        )
        main = next(x for x in graph["ios_binaries"]
                    if x["path"].endswith("/ChatGPT.app/ChatGPT"))
        self.assertEqual(main["embedded_dependency_edges"][0]["resolved_embedded_path"],
                         "Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT")
        self.assertNotIn("Watch.app/Watch", [x["path"] for x in graph["ios_binaries"]])

    def test_weak_and_lazy_links_are_not_hard_blockers(self) -> None:
        from scripts.compat_loader_graph import build_graph

        graph = build_graph({"binaries": [{
            "path": "Payload/ChatGPT.app/ChatGPT",
            "slices": [{"platform": "iOS", "dylibs": [
                {"name": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit", "kind": "weak"},
                {"name": "/System/Library/Frameworks/MarketplaceKit.framework/MarketplaceKit", "kind": "lazy"},
            ]}],
        }]})
        self.assertEqual(graph["target_summaries"]["iOS 16.2"]["affected_binary_count"]
                         if "affected_binary_count" in graph["target_summaries"]["iOS 16.2"] else
                         graph["target_summaries"]["iOS 16.2"]["affected_ios_binary_count"], 0)

