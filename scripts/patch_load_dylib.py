#!/usr/bin/env python3
"""Add one LC_LOAD_DYLIB command to an arm64 little-endian Mach-O without moving sections.

This deliberately edits only a copied executable. The resulting code signature is invalid
until the app is re-signed by the intended installation workflow (for example TrollStore).
"""
from __future__ import annotations

import argparse
import pathlib
import struct
import sys

MH_MAGIC_64 = 0xFEEDFACF
LC_SEGMENT_64 = 0x19
LC_LOAD_DYLIB = 0x0C
LC_RPATH = 0x8000001C
HEADER_SIZE = 32
SEGMENT_HEADER_SIZE = 72
SECTION_SIZE = 80


def inspect(data: bytes) -> dict:
    if len(data) < HEADER_SIZE:
        raise ValueError("file is shorter than a 64-bit Mach-O header")
    magic, cputype, cpusubtype, filetype, ncmds, sizeofcmds, flags, reserved = struct.unpack_from(
        "<IiiIIIII", data, 0
    )
    if magic != MH_MAGIC_64:
        raise ValueError("expected little-endian MH_MAGIC_64")
    if cputype != 0x0100000C:
        raise ValueError(f"expected arm64 CPU type, got 0x{cputype:x}")

    cursor = HEADER_SIZE
    end = HEADER_SIZE + sizeofcmds
    if end > len(data):
        raise ValueError("load-command table extends beyond file")

    first_section_offset = None
    rpaths: list[str] = []
    dylibs: list[str] = []
    for _ in range(ncmds):
        if cursor + 8 > end:
            raise ValueError("truncated load-command header")
        cmd, cmdsize = struct.unpack_from("<II", data, cursor)
        if cmdsize < 8 or cursor + cmdsize > end:
            raise ValueError("invalid load-command size")

        if cmd == LC_SEGMENT_64:
            if cmdsize < SEGMENT_HEADER_SIZE:
                raise ValueError("short LC_SEGMENT_64")
            nsects = struct.unpack_from("<I", data, cursor + 64)[0]
            expected = SEGMENT_HEADER_SIZE + nsects * SECTION_SIZE
            if expected > cmdsize:
                raise ValueError("section table exceeds segment command")
            for index in range(nsects):
                section = cursor + SEGMENT_HEADER_SIZE + index * SECTION_SIZE
                size = struct.unpack_from("<Q", data, section + 40)[0]
                offset = struct.unpack_from("<I", data, section + 48)[0]
                if size and offset:
                    first_section_offset = offset if first_section_offset is None else min(
                        first_section_offset, offset
                    )

        if cmd in (LC_LOAD_DYLIB, LC_RPATH):
            name_offset = struct.unpack_from("<I", data, cursor + 8)[0]
            if name_offset >= cmdsize:
                raise ValueError("string offset outside load command")
            name = data[cursor + name_offset:cursor + cmdsize].split(b"\\0", 1)[0].decode(
                "utf-8", "strict"
            )
            (dylibs if cmd == LC_LOAD_DYLIB else rpaths).append(name)
        cursor += cmdsize

    if cursor != end:
        raise ValueError("load-command sizes do not equal sizeofcmds")
    if first_section_offset is None:
        raise ValueError("no file-backed section found; refusing to guess header padding")
    return {
        "ncmds": ncmds,
        "sizeofcmds": sizeofcmds,
        "commands_end": end,
        "first_section_offset": first_section_offset,
        "header_padding": first_section_offset - end,
        "rpaths": rpaths,
        "dylibs": dylibs,
    }


def add_load_command(data: bytes, install_name: str) -> tuple[bytes, dict]:
    info = inspect(data)
    if install_name in info["dylibs"]:
        raise ValueError(f"load command already exists: {install_name}")
    if not install_name.startswith("@loader_path/"):
        raise ValueError("only an explicit @loader_path/ install name is accepted")
    encoded = install_name.encode("utf-8") + b"\\0"
    cmdsize = (24 + len(encoded) + 7) & ~7
    if cmdsize > info["header_padding"]:
        raise ValueError(
            f"not enough header padding: need {cmdsize}, have {info['header_padding']}"
        )

    command = struct.pack("<IIIIII", LC_LOAD_DYLIB, cmdsize, 24, 0, 0, 0)
    command += encoded
    command += b"\\0" * (cmdsize - len(command))

    patched = bytearray(data)
    insert_at = info["commands_end"]
    patched[insert_at:insert_at + cmdsize] = command
    struct.pack_into("<I", patched, 16, info["ncmds"] + 1)
    struct.pack_into("<I", patched, 20, info["sizeofcmds"] + cmdsize)

    verified = inspect(bytes(patched))
    if install_name not in verified["dylibs"]:
        raise ValueError("post-patch verification did not find the new dylib")
    if verified["first_section_offset"] != info["first_section_offset"]:
        raise ValueError("section offsets changed unexpectedly")
    if verified["header_padding"] != info["header_padding"] - cmdsize:
        raise ValueError("unexpected header-padding change")
    return bytes(patched), verified


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("macho", type=pathlib.Path)
    parser.add_argument("install_name")
    parser.add_argument("--output", type=pathlib.Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    original = args.macho.read_bytes()
    info = inspect(original)
    print(f"Existing load commands: {info['ncmds']}")
    print(f"Header padding: {info['header_padding']} bytes")
    print(f"RPATHs: {info['rpaths']}")
    if not any(path == "@executable_path/Frameworks" for path in info["rpaths"]):
        raise SystemExit("required @executable_path/Frameworks RPATH not found")

    patched, result = add_load_command(original, args.install_name)
    print(f"Verified new load command: {args.install_name}")
    print(f"Remaining header padding: {result['header_padding']} bytes")
    if args.dry_run:
        print("Dry run: no file written")
        return 0
    if not args.output:
        parser.error("--output is required unless --dry-run is used")
    args.output.write_bytes(patched)
    print(f"Wrote {args.output}; its code signature is now invalid and must be re-signed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
