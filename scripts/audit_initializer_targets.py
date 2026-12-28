#!/usr/bin/env python3
"""Resolve Mach-O static initializer slots through dyld chained fixups.

Read-only audit. A slot is called resolved only when its chained pointer is
decoded as a rebase and the target maps into an executable __text section.
Unresolved/raw words are never treated as callable initializer addresses.
"""
from __future__ import annotations

import argparse
import json
import struct
import tempfile
import zipfile
from pathlib import Path

try:
    from .trace_release_startup import inspect_chained_fixup
except ImportError:  # direct script execution
    from trace_release_startup import inspect_chained_fixup

TARGETS = {
    "main": "Payload/ChatGPT.app/ChatGPT",
    "core": "Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT",
    "platform": "Payload/ChatGPT.app/Frameworks/OpenAIXPlat.framework/OpenAIXPlat",
}
MH_MAGIC_64 = 0xFEEDFACF
LC_SEGMENT_64 = 0x19
INIT_NAMES = {"__mod_init_func", "__init_offsets"}


def parse_sections(data: bytes) -> tuple[list[dict], int]:
    if len(data) < 32 or struct.unpack_from("<I", data)[0] != MH_MAGIC_64:
        raise ValueError("expected thin little-endian 64-bit Mach-O")
    header = struct.unpack_from("<IiiIIIII", data, 0)
    cpu_type, ncmds = header[1], header[4]
    if cpu_type != 0x0100000C:
        raise ValueError(f"expected arm64 Mach-O, got cpu_type={cpu_type:#x}")
    cursor = 32
    sections: list[dict] = []
    image_base: int | None = None
    for _ in range(ncmds):
        if cursor + 8 > len(data):
            raise ValueError("truncated load command")
        command, command_size = struct.unpack_from("<II", data, cursor)
        if command_size < 8 or cursor + command_size > len(data):
            raise ValueError("malformed load command")
        if command == LC_SEGMENT_64 and command_size >= 72:
            segname = data[cursor + 8:cursor + 24].split(b"\0", 1)[0].decode("ascii", "replace")
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", data, cursor + 24)
            if vmsize and segname == "__TEXT":
                image_base = vmaddr
            elif vmsize and image_base is None:
                image_base = vmaddr
            nsects = struct.unpack_from("<I", data, cursor + 64)[0]
            sec_cursor = cursor + 72
            for _ in range(nsects):
                if sec_cursor + 80 > cursor + command_size:
                    raise ValueError("truncated section table")
                sectname = data[sec_cursor:sec_cursor + 16].split(b"\0", 1)[0].decode("ascii", "replace")
                sec_segname = data[sec_cursor + 16:sec_cursor + 32].split(b"\0", 1)[0].decode("ascii", "replace")
                addr, size, offset = struct.unpack_from("<QQI", data, sec_cursor + 32)
                flags = struct.unpack_from("<I", data, sec_cursor + 64)[0]
                sections.append({
                    "segment": sec_segname or segname, "name": sectname,
                    "address": addr, "size": size, "offset": offset,
                    "section_type": flags & 0xFF,
                })
                sec_cursor += 80
        cursor += command_size
    if image_base is None:
        raise ValueError("Mach-O has no non-empty segment")
    return sections, image_base


def resolve_init_offset(raw: int, image_base: int, text_ranges: list[tuple[int, int]]) -> dict:
    """Resolve S_INIT_FUNC_OFFSETS entries relative to the Mach-O image base."""
    signed_offset = raw - (1 << 32) if raw & 0x80000000 else raw
    target = image_base + signed_offset
    in_text = any(start <= target < end for start, end in text_ranges)
    return {"signed_offset": signed_offset, "target": hex(target),
            "target_in_text": in_text,
            "status": "resolved-text" if in_text else "resolved-nontext"}


def audit_image(label: str, path: Path) -> dict:
    data = path.read_bytes()
    sections, image_base = parse_sections(data)
    text_ranges = [(s["address"], s["address"] + s["size"])
                   for s in sections if s["segment"] == "__TEXT" and s["name"] == "__text"]
    results = []
    for section in sections:
        if section["name"] not in INIT_NAMES and section["section_type"] not in (0x09, 0x16):
            continue
        width = 4 if section["name"] == "__init_offsets" or section["section_type"] == 0x16 else 8
        start, end = section["offset"], section["offset"] + section["size"]
        if end > len(data) or section["size"] % width:
            results.append({"section": section["name"], "error": "invalid section bounds or entry width"})
            continue
        for index in range(0, section["size"], width):
            slot = section["address"] + index
            raw = int.from_bytes(data[start + index:start + index + width], "little")
            row = {"section": section["name"], "slot": hex(slot), "raw": hex(raw)}
            if width == 4:
                row.update(resolve_init_offset(raw, image_base, text_ranges))
            else:
                try:
                    fixup = inspect_chained_fixup(path, slot)
                except (RuntimeError, struct.error, ValueError) as exc:
                    fixup = {"found": False, "reason": str(exc)}
                row["fixup"] = fixup
                target = fixup.get("rebase_target_vm_address") if fixup.get("found") and not fixup.get("bind") else None
                if target:
                    address = int(target, 16)
                    row["target"] = target
                    row["target_in_text"] = any(lo <= address < hi for lo, hi in text_ranges)
                    row["status"] = "resolved-text" if row["target_in_text"] else "resolved-nontext"
                    match = next((s for s in sections if s["address"] <= address < s["address"] + s["size"]), None)
                    row["target_section"] = f'{match["segment"]},{match["name"]}' if match else None
                elif fixup.get("found") and fixup.get("bind"):
                    row["status"] = "unexpected-bind"
                else:
                    row["status"] = "unresolved"
            results.append(row)
    counts = {}
    for row in results:
        status = row.get("status", "error")
        counts[status] = counts.get(status, 0) + 1
    return {"image": label, "path": str(path), "image_base": hex(image_base),
            "text_ranges": [[hex(a), hex(b)] for a, b in text_ranges],
            "initializer_count": len(results), "status_counts": counts,
            "initializers": results}


def write_json_report(report: dict, path: Path) -> None:
    """Write strict JSON with a real trailing newline."""
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ipa", required=True, type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    report = {"scope": "Static initializer-slot and chained-rebase audit; not runtime execution proof.",
              "images": []}
    with tempfile.TemporaryDirectory(prefix="initializer-audit-") as temp:
        with zipfile.ZipFile(args.ipa) as archive:
            members = set(archive.namelist())
            for label, member in TARGETS.items():
                if member not in members:
                    raise SystemExit(f"required Mach-O image missing: {member}")
                image = Path(temp) / label
                image.write_bytes(archive.read(member))
                report["images"].append(audit_image(label, image))
    for image in report["images"]:
        print(f'[{image["image"]}] initializer_count={image["initializer_count"]} status_counts={image["status_counts"]}')
        for row in image["initializers"]:
            print("  " + json.dumps({k: v for k, v in row.items() if k != "fixup"}, sort_keys=True))
    if args.json:
        write_json_report(report, args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
