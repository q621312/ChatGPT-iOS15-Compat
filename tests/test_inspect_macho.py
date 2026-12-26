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


if __name__ == "__main__":
    unittest.main()
