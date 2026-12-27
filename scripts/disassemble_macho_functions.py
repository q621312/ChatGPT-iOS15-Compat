#!/usr/bin/env python3
"""Disassemble selected Mach-O functions without scanning an entire large image.

Uses LC_FUNCTION_STARTS to find exact function boundaries, extracts only the
requested function bytes, wraps them in a minimal arm64 Mach-O object, and
asks llvm-objdump to disassemble that small object. Intended for static
inspection of user-supplied binaries; it does not execute target code.
"""
from __future__ import annotations

import argparse
import bisect
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_OBJDUMP = "/usr/local/swift/usr/bin/llvm-objdump"
MH_MAGIC_64 = 0xFEEDFACF
LC_SEGMENT_64 = 0x19


def run(args: list[str], timeout: int = 180) -> str:
    try:
        return subprocess.check_output(
            args, text=True, stderr=subprocess.STDOUT, timeout=timeout
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        output = getattr(exc, "output", b"") or b""
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        raise RuntimeError(f"command failed: {' '.join(args)}\n{output}") from exc


def parse_macho(path: Path) -> tuple[bytes, list[tuple[str, int, int, int, int]]]:
    raw = path.read_bytes()
    if len(raw) < 32:
        raise RuntimeError("file is too small for a 64-bit Mach-O header")
    magic, cputype, cpusubtype, filetype, ncmds, sizeofcmds, flags, reserved = (
        struct.unpack_from("<IiiIIIII", raw, 0)
    )
    if magic != MH_MAGIC_64 or cputype != 0x0100000C:
        raise RuntimeError("only thin little-endian arm64 Mach-O images are supported")
    segments = []
    offset = 32
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", raw, offset)
        if cmdsize < 8 or offset + cmdsize > len(raw):
            raise RuntimeError("malformed Mach-O load command")
        if cmd == LC_SEGMENT_64:
            name = raw[offset + 8:offset + 24].split(b"\0", 1)[0].decode("ascii", "replace")
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", raw, offset + 24)
            segments.append((name, vmaddr, vmsize, fileoff, filesize))
        offset += cmdsize
    return raw, segments


def function_starts(objdump: str, image: Path) -> list[int]:
    output = run([objdump, "--macho", "--function-starts", str(image)])
    starts = []
    for line in output.splitlines():
        match = re.fullmatch(r"\s*([0-9a-fA-F]{16})\s*", line)
        if match:
            starts.append(int(match.group(1), 16))
    if not starts:
        raise RuntimeError("llvm-objdump returned no LC_FUNCTION_STARTS entries")
    return starts


def make_slice(
    raw: bytes,
    segments: list[tuple[str, int, int, int, int]],
    address: int,
    size: int,
    output: Path,
) -> None:
    file_address = None
    for name, vmaddr, vmsize, fileoff, filesize in segments:
        if name == "__TEXT" and vmaddr <= address and address + size <= vmaddr + filesize:
            file_address = fileoff + (address - vmaddr)
            break
    if file_address is None:
        raise RuntimeError(f"0x{address:x} is not fully file-backed by __TEXT")
    code = raw[file_address:file_address + size]
    if len(code) != size or not code:
        raise RuntimeError(f"could not read function bytes at 0x{address:x}")

    header = struct.pack("<IiiIIIII", MH_MAGIC_64, 0x0100000C, 0, 2, 1, 152, 0, 0)
    segname = b"__TEXT" + b"\0" * 10
    sectname = b"__text" + b"\0" * 10
    segment = struct.pack(
        "<II16sQQQQiiII", LC_SEGMENT_64, 152, segname,
        address, size, 0x1000, len(code), 7, 5, 1, 0
    )
    section = struct.pack(
        "<16s16sQQIIIIIIII", sectname, segname,
        address, size, 0x1000, 2, 0, 0, 0x80000400, 0, 0, 0
    )
    prefix = header + segment + section
    output.write_bytes(prefix + b"\0" * (0x1000 - len(prefix)) + code)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("addresses", nargs="+", help="hex or decimal function-start addresses")
    parser.add_argument("--objdump", default=DEFAULT_OBJDUMP)
    parser.add_argument("--max-bytes", type=int, default=8192)
    parser.add_argument("--containing-function", action="store_true",
                        help="resolve an instruction address to its containing LC_FUNCTION_STARTS function")
    parser.add_argument("--fallback-window", type=int, default=0,
                        help="when no function boundary is available, disassemble this many bytes from the requested address; this is a raw window, not a function")
    args = parser.parse_args()

    try:
        raw, segments = parse_macho(args.image)
        starts = function_starts(args.objdump, args.image)
        with tempfile.TemporaryDirectory(prefix="macho-fn-") as temp:
            for item in args.addresses:
                address = int(item, 0)
                index = bisect.bisect_left(starts, address)
                if index < len(starts) and starts[index] == address:
                    function_address = address
                    function_index = index
                elif args.containing_function:
                    function_index = index - 1
                    if function_index < 0:
                        function_address = None
                    else:
                        function_address = starts[function_index]
                else:
                    print(f"## 0x{address:x}: not an exact LC_FUNCTION_STARTS entry")
                    continue
                valid_function = function_address is not None
                if valid_function:
                    end = (starts[function_index + 1]
                           if function_index + 1 < len(starts)
                           else function_address + 4)
                    valid_function = function_address <= address < end
                if valid_function:
                    size = end - function_address
                    if size > args.max_bytes:
                        valid_function = False
                if not valid_function:
                    if not args.fallback_window:
                        print(f"## 0x{address:x}: no containing LC_FUNCTION_STARTS function")
                        continue
                    size = min(args.fallback_window, args.max_bytes)
                    slice_address = address
                    header_kind = "window"
                else:
                    slice_address = function_address
                    header_kind = "function"
                sliced = Path(temp) / f"{header_kind}-{slice_address:x}.macho"
                make_slice(raw, segments, slice_address, size, sliced)
                if header_kind == "function":
                    print(f"## 0x{address:x} (function=0x{function_address:x}, size={size})")
                else:
                    print(f"## 0x{address:x} (window=0x{slice_address:x}, size={size})")
                print(run([args.objdump, "--macho", "--disassemble", str(sliced)], 30).strip())
    except (RuntimeError, ValueError, struct.error) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
