#!/usr/bin/env python3
"""Audit Mach-O initializer and startup metadata sections in a private IPA.

Read-only. Supports thin 64-bit Mach-O entries and does not resolve dyld
chained fixups, execute code, or upload/extract proprietary binaries.
"""
from __future__ import annotations

import argparse
import json
import struct
import zipfile

MH_MAGIC_64 = 0xFEEDFACF
LC_SEGMENT_64 = 0x19
S_MOD_INIT_FUNC_POINTERS = 0x9
S_INIT_FUNC_OFFSETS = 0x16

METADATA_NAMES = {
    "__objc_classlist", "__objc_nlclslist", "__objc_catlist",
    "__objc_nlcatlist", "__objc_protolist", "__swift5_types",
    "__swift5_proto", "__swift5_protos", "__swift5_fieldmd",
    "__swift5_assocty", "__swift5_capture", "__swift5_typeref",
    "__swift5_reflstr", "__constg_swiftt", "__swift5_entry",
    "__swift5_types2",
}
OBJC_POINTER_ARRAYS = {
    "__objc_classlist", "__objc_nlclslist", "__objc_catlist",
    "__objc_nlcatlist", "__objc_protolist",
}


def inspect_thin(data: bytes) -> dict | None:
    if len(data) < 32 or struct.unpack_from("<I", data, 0)[0] != MH_MAGIC_64:
        return None
    header = struct.unpack_from("<IiiIIIII", data, 0)
    _, cpu_type, _, file_type, ncmds, _, _, _ = header
    cursor = 32
    sections: list[dict] = []
    for _ in range(ncmds):
        if cursor + 8 > len(data):
            break
        command, command_size = struct.unpack_from("<II", data, cursor)
        if command_size < 8 or cursor + command_size > len(data):
            break
        if command == LC_SEGMENT_64 and command_size >= 72:
            nsects = struct.unpack_from("<I", data, cursor + 64)[0]
            section_cursor = cursor + 72
            for _section in range(nsects):
                if section_cursor + 80 > cursor + command_size:
                    break
                sectname = data[section_cursor:section_cursor + 16].split(b"\0", 1)[0].decode("ascii", "replace")
                segname = data[section_cursor + 16:section_cursor + 32].split(b"\0", 1)[0].decode("ascii", "replace")
                addr, size, offset = struct.unpack_from("<QQI", data, section_cursor + 32)
                flags = struct.unpack_from("<I", data, section_cursor + 64)[0]
                sections.append({
                    "segment": segname, "name": sectname, "address": addr,
                    "size": size, "offset": offset, "flags": flags,
                    "section_type": flags & 0xFF,
                })
                section_cursor += 80
        cursor += command_size

    text_ranges = [
        (s["address"], s["address"] + s["size"])
        for s in sections if s["segment"] == "__TEXT" and s["name"] == "__text"
    ]
    initializer_sections = []
    for section in sections:
        name = section["name"]
        kind = section["section_type"]
        if name != "__init_offsets" and name != "__mod_init_func" and kind not in (
            S_INIT_FUNC_OFFSETS, S_MOD_INIT_FUNC_POINTERS
        ):
            continue
        start, end = section["offset"], section["offset"] + section["size"]
        entries = []
        if start <= len(data) and end <= len(data):
            raw = data[start:end]
            if name == "__init_offsets" or kind == S_INIT_FUNC_OFFSETS:
                for index in range(0, len(raw) - 3, 4):
                    address = struct.unpack_from("<I", raw, index)[0]
                    in_text = any(lo <= address < hi for lo, hi in text_ranges)
                    entries.append({
                        "address_or_offset": hex(address),
                        "inside_text_section": in_text,
                    })
            else:
                for index in range(0, len(raw) - 7, 8):
                    pointer = struct.unpack_from("<Q", raw, index)[0]
                    entries.append({
                        "raw_pointer": hex(pointer),
                        "resolved": False,
                        "note": "dyld/chained-fixup rebasing is not decoded",
                    })
        initializer_sections.append({
            "segment": section["segment"], "name": name,
            "section_address": hex(section["address"]),
            "size_bytes": section["size"], "entry_count": len(entries),
            "entries": entries,
        })

    metadata = []
    for section in sections:
        if section["name"] not in METADATA_NAMES:
            continue
        slots = None
        if section["name"] in OBJC_POINTER_ARRAYS:
            slots = section["size"] // 8
        metadata.append({
            "segment": section["segment"], "name": section["name"],
            "size_bytes": section["size"], "pointer_slots": slots,
        })

    return {
        "cpu_type": cpu_type, "file_type": file_type,
        "text_ranges": [[hex(a), hex(b)] for a, b in text_ranges],
        "initializer_sections": initializer_sections,
        "metadata_sections": metadata,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", help="Path to a privately held IPA")
    parser.add_argument("--all-binaries", action="store_true",
                        help="Inspect every thin 64-bit Mach-O entry")
    parser.add_argument("--json", dest="json_path",
                        help="Write the report as JSON")
    args = parser.parse_args()

    targets = {
        "Payload/ChatGPT.app/ChatGPT",
        "Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT",
        "Payload/ChatGPT.app/Frameworks/OpenAIXPlat.framework/OpenAIXPlat",
    }
    report = {
        "scope": "Static section metadata only; no code execution, symbol-to-call mapping, or dyld fixup resolution.",
        "binaries": [],
    }
    with zipfile.ZipFile(args.ipa) as archive:
        for path in archive.namelist():
            if path.endswith("/") or (not args.all_binaries and path not in targets):
                continue
            try:
                data = archive.read(path)
            except (KeyError, OSError, RuntimeError):
                continue
            result = inspect_thin(data)
            if result is not None:
                report["binaries"].append({
                    "path": path, "size_bytes": len(data), **result
                })

    for binary in report["binaries"]:
        print(f"\n{binary['path']}")
        if not binary["initializer_sections"]:
            print("  no recognized static initializer section")
        for section in binary["initializer_sections"]:
            print(f"  {section['segment']},{section['name']}: "
                  f"{section['entry_count']} entries")
            for entry in section["entries"]:
                print("    " + json.dumps(entry, ensure_ascii=False))
        for section in binary["metadata_sections"]:
            slots = section["pointer_slots"]
            suffix = f"; pointer slots={slots}" if slots is not None else ""
            print(f"  metadata {section['name']}: "
                  f"{section['size_bytes']} bytes{suffix}")

    if args.json_path:
        with open(args.json_path, "w", encoding="utf-8") as output:
            json.dump(report, output, indent=2)
            output.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
