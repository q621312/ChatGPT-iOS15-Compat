#!/usr/bin/env python3
"""Read-only inventory of Mach-O deployment targets in an IPA.

The tool reports metadata only. It does not modify, extract, sign, or patch binaries.
"""
from __future__ import annotations

import argparse
import collections
import json
import struct
import zipfile
from pathlib import PurePosixPath

MH_MAGIC_64 = 0xFEEDFACF
MH_CIGAM_64 = 0xCFFAEDFE
FAT_MAGIC = 0xCAFEBABE
FAT_CIGAM = 0xBEBAFECA
FAT_MAGIC_64 = 0xCAFEBABF
FAT_CIGAM_64 = 0xBFBAFECA

LC_LOAD_DYLIB = 0x0C
LC_LOAD_WEAK_DYLIB = 0x80000018
LC_REEXPORT_DYLIB = 0x8000001F
LC_LOAD_UPWARD_DYLIB = 0x80000023
LC_LAZY_LOAD_DYLIB = 0x20
LC_BUILD_VERSION = 0x32
LC_VERSION_MIN_IPHONEOS = 0x25

PLATFORMS = {
    2: "iOS",
    4: "watchOS",
    6: "Mac Catalyst",
    7: "iOS Simulator",
    8: "tvOS",
    9: "watchOS Simulator",
    11: "visionOS",
}
LINK_KINDS = {
    LC_LOAD_DYLIB: "strong",
    LC_LOAD_WEAK_DYLIB: "weak",
    LC_REEXPORT_DYLIB: "reexport",
    LC_LOAD_UPWARD_DYLIB: "upward",
    LC_LAZY_LOAD_DYLIB: "lazy",
}


def packed_version(value: int) -> str:
    return ".".join(str((value >> shift) & 0xFF) for shift in (16, 8, 0))


def parse_thin(data: bytes, offset: int = 0, size: int | None = None) -> dict | None:
    if size is None:
        size = len(data) - offset
    if size < 32:
        return None

    magic = struct.unpack_from("<I", data, offset)[0]
    if magic == MH_MAGIC_64:
        endian = "<"
    elif magic == MH_CIGAM_64:
        endian = ">"
    else:
        return None

    _, cpu_type, _, file_type, command_count, command_bytes, _, _ = (
        struct.unpack_from(endian + "IiiIIIII", data, offset)
    )
    cursor = offset + 32
    command_end = min(offset + size, cursor + command_bytes)
    min_os = sdk = platform = None
    dylibs = []

    for _ in range(command_count):
        if cursor + 8 > command_end:
            break
        command, command_size = struct.unpack_from(endian + "II", data, cursor)
        if command_size < 8 or cursor + command_size > command_end:
            break

        if command == LC_BUILD_VERSION and command_size >= 24:
            _, _, platform_id, min_value, sdk_value, _ = struct.unpack_from(
                endian + "IIIIII", data, cursor
            )
            min_os = packed_version(min_value)
            sdk = packed_version(sdk_value)
            platform = PLATFORMS.get(platform_id, str(platform_id))
        elif command == LC_VERSION_MIN_IPHONEOS and command_size >= 16:
            _, _, min_value, sdk_value = struct.unpack_from(
                endian + "IIII", data, cursor
            )
            min_os = packed_version(min_value)
            sdk = packed_version(sdk_value)
            platform = "iOS"
        elif command in LINK_KINDS and command_size >= 24:
            name_offset = struct.unpack_from(endian + "I", data, cursor + 8)[0]
            if 0 <= name_offset < command_size:
                raw_name = data[cursor + name_offset : cursor + command_size]
                name = raw_name.split(b"\0", 1)[0].decode("utf-8", "replace")
                dylibs.append({"name": name, "kind": LINK_KINDS[command]})
        cursor += command_size

    return {
        "cpu_type": cpu_type,
        "file_type": file_type,
        "min_os": min_os,
        "sdk": sdk,
        "platform": platform,
        "dylibs": dylibs,
    }


def parse_macho(data: bytes) -> list[dict]:
    if len(data) < 4:
        return []
    magic = struct.unpack_from(">I", data, 0)[0]
    if magic in (FAT_MAGIC, FAT_CIGAM, FAT_MAGIC_64, FAT_CIGAM_64):
        endian = ">" if magic in (FAT_MAGIC, FAT_MAGIC_64) else "<"
        is_64 = magic in (FAT_MAGIC_64, FAT_CIGAM_64)
        count = struct.unpack_from(endian + "I", data, 4)[0]
        cursor = 8
        results = []
        for _ in range(min(count, 64)):
            if is_64:
                if cursor + 32 > len(data):
                    break
                _, _, offset, size, _, _ = struct.unpack_from(
                    endian + "iiQQII", data, cursor
                )
                cursor += 32
            else:
                if cursor + 20 > len(data):
                    break
                _, _, offset, size, _ = struct.unpack_from(
                    endian + "iiIII", data, cursor
                )
                cursor += 20
            if offset + size <= len(data):
                item = parse_thin(data, offset, size)
                if item:
                    results.append(item)
        return results

    item = parse_thin(data)
    return [item] if item else []


def inventory(ipa_path: str) -> dict:
    with zipfile.ZipFile(ipa_path) as archive:
        names = archive.namelist()
        app_prefix = next(
            (name.split("/")[1] for name in names
             if name.startswith("Payload/") and name.count("/") >= 2),
            None,
        )
        if not app_prefix:
            raise ValueError("No Payload/*.app bundle found")
        info_path = f"Payload/{app_prefix}/Info.plist"
        import plistlib
        info = plistlib.loads(archive.read(info_path))

        binaries = []
        for name in names:
            if name.endswith("/") or name.startswith("__MACOSX/"):
                continue
            try:
                data = archive.read(name)
            except (KeyError, OSError, RuntimeError):
                continue
            slices = parse_macho(data)
            if slices:
                binaries.append({
                    "path": name,
                    "size_bytes": len(data),
                    "slices": slices,
                })

    return {
        "bundle": info.get("CFBundleIdentifier"),
        "version": info.get("CFBundleShortVersionString"),
        "build": info.get("CFBundleVersion"),
        "plist_minimum_os": info.get("MinimumOSVersion"),
        "macho_file_count": len(binaries),
        "binaries": binaries,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", help="Path to a privately held IPA file")
    parser.add_argument("--json", dest="json_path", help="Write full metadata report to this path")
    args = parser.parse_args()

    try:
        report = inventory(args.ipa)
    except (OSError, zipfile.BadZipFile, KeyError, ValueError) as error:
        parser.error(str(error))

    counts = collections.Counter()
    for binary in report["binaries"]:
        for item in binary["slices"]:
            counts[(item["platform"], item["min_os"])] += 1

    print(f"Bundle: {report['bundle']}")
    print(f"Version/build: {report['version']} / {report['build']}")
    print(f"Info.plist minimum OS: {report['plist_minimum_os']}")
    print(f"Detected Mach-O files: {report['macho_file_count']}")
    for (platform, minimum), count in sorted(counts.items(), key=lambda x: (str(x[0][0]), str(x[0][1]))):
        print(f"  {platform} {minimum}: {count}")

    if args.json_path:
        with open(args.json_path, "w", encoding="utf-8") as output:
            json.dump(report, output, indent=2)
            output.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
