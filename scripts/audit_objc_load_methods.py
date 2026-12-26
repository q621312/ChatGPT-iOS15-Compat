#!/usr/bin/env python3
"""Audit Objective-C +load methods in a Mach-O image using llvm-objdump.

This is a static metadata audit. It resolves __objc_nlclslist entries, their
metaclass method lists, selector names, and relative IMP addresses. It does not
execute code or prove that a particular class load causes an OS compatibility
failure.
"""
from __future__ import annotations
import argparse
import re
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

DEFAULT_OBJDUMP = "/usr/local/swift/usr/bin/llvm-objdump"


def run_objdump(objdump: str, image: Path, *args: str) -> str:
    try:
        return subprocess.check_output(
            [objdump, "--macho", *args, str(image)],
            text=True,
            stderr=subprocess.STDOUT,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f"llvm-objdump failed for {image}: {exc}") from exc


def section_vmas(objdump: str, image: Path) -> dict[str, tuple[int, int]]:
    output = run_objdump(objdump, image, "--section-headers")
    result: dict[str, tuple[int, int]] = {}
    for line in output.splitlines():
        m = re.match(
            r"\s*\d+\s+(\S+)\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]{16})\s+",
            line,
        )
        if m:
            result[m.group(1)] = (int(m.group(3), 16), int(m.group(2), 16))
    return result


def section_bytes(objdump: str, image: Path, name: str) -> dict[int, int]:
    output = run_objdump(objdump, image, "--full-contents", f"--section={name}")
    data: dict[int, int] = {}
    for line in output.splitlines():
        if line.startswith("Contents of ("):
            break  # Ignore llvm-objdump's second, word-formatted view.
        m = re.match(
            r"^\s*([0-9a-fA-F]{1,16})\s+((?:[0-9a-fA-F]{8}\s*)+)",
            line,
        )
        if not m:
            continue
        address = int(m.group(1), 16)
        raw = bytes.fromhex("".join(m.group(2).split()))
        for offset, byte in enumerate(raw):
            data[address + offset] = byte
    return data


def read(data: dict[int, int], address: int, size: int) -> bytes | None:
    try:
        return bytes(data[address + i] for i in range(size))
    except KeyError:
        return None


def i32(data: dict[int, int], address: int) -> int | None:
    raw = read(data, address, 4)
    return struct.unpack("<i", raw)[0] if raw else None


def u64(data: dict[int, int], address: int) -> int | None:
    raw = read(data, address, 8)
    return struct.unpack("<Q", raw)[0] if raw else None


def chained_target(value: int | None) -> int | None:
    # The inspected arm64 images use DYLD_CHAINED_PTR_64_OFFSET (format 6).
    return value & ((1 << 36) - 1) if value is not None else None


def cstring(data: dict[int, int], address: int | None) -> str:
    if address is None:
        return "<unresolved>"
    chars = bytearray()
    for offset in range(512):
        byte = data.get(address + offset)
        if byte is None:
            return "<out-of-section>"
        if byte == 0:
            return chars.decode("utf-8", "replace")
        chars.append(byte)
    return "<unterminated>"


@dataclass
class LoadMethod:
    class_name: str
    selector: str
    imp: int
    in_text: bool


def audit(image: Path, objdump: str) -> tuple[list[LoadMethod], dict[str, tuple[int, int]]]:
    sections = section_vmas(objdump, image)
    required = [
        "__objc_nlclslist", "__objc_data", "__objc_const", "__objc_classname",
        "__objc_methlist", "__objc_methname", "__objc_selrefs", "__text",
    ]
    missing = [name for name in required if name not in sections]
    if missing:
        raise RuntimeError(f"{image}: missing required sections: {', '.join(missing)}")

    blobs = {name: section_bytes(objdump, image, name) for name in required[:-1]}
    nl = blobs["__objc_nlclslist"]
    od = blobs["__objc_data"]
    oc = blobs["__objc_const"]
    cn = blobs["__objc_classname"]
    method_lists = blobs["__objc_methlist"]
    method_names = blobs["__objc_methname"]
    selector_refs = blobs["__objc_selrefs"]
    text_start, text_size = sections["__text"]
    text_end = text_start + text_size
    if not nl:
        return [], sections

    start = min(nl)
    end = max(nl) + 1
    if (end - start) % 8:
        raise RuntimeError(f"{image}: malformed __objc_nlclslist size")

    results: list[LoadMethod] = []
    for slot in range(start, end, 8):
        cls = chained_target(u64(nl, slot))
        if cls is None:
            continue
        isa = chained_target(u64(od, cls))
        class_ro = chained_target(u64(od, cls + 32))
        if isa is None or class_ro is None:
            continue

        class_name_ptr = chained_target(u64(oc, class_ro + 24))
        class_name = cstring(cn, class_name_ptr)
        meta_ro = chained_target(u64(od, isa + 32))
        if meta_ro is None:
            continue
        method_list = chained_target(u64(oc, meta_ro + 32))
        if method_list is None:
            continue

        header = read(method_lists, method_list, 8)
        if not header:
            continue
        flags, count = struct.unpack("<II", header)
        entry_size = flags & 0xFFFF
        if entry_size < 12 or entry_size > 64 or count > 10000:
            continue

        for index in range(count):
            entry = method_list + 8 + index * entry_size
            name_delta = i32(method_lists, entry)
            imp_delta = i32(method_lists, entry + 8)
            if name_delta is None or imp_delta is None:
                continue
            selector_ref = entry + name_delta
            selector_ptr = chained_target(u64(selector_refs, selector_ref))
            selector = cstring(method_names, selector_ptr)
            if selector != "load":
                continue
            imp = entry + 8 + imp_delta
            results.append(
                LoadMethod(class_name, selector, imp, text_start <= imp < text_end)
            )
    return results, sections


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="path to an extracted Mach-O image")
    parser.add_argument(
        "--objdump", default=DEFAULT_OBJDUMP, help="llvm-objdump executable"
    )
    args = parser.parse_args()
    try:
        methods, sections = audit(args.image, args.objdump)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    text_start, text_size = sections["__text"]
    print(f"Image: {args.image}")
    print(f"__text: 0x{text_start:x}-0x{text_start + text_size:x}")
    print(f"Non-lazy +load methods: {len(methods)}")
    for method in methods:
        status = "inside __text" if method.in_text else "OUTSIDE __text"
        print(f"0x{method.imp:08x}\t{status}\t{method.class_name} +{method.selector}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
