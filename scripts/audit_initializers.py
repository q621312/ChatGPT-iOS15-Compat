#!/usr/bin/env python3
"""Read-only Mach-O static-initializer and metadata inventory for a private IPA.

Supports thin 64-bit Mach-O slices. It does not modify, sign, or upload binaries.
For __init_offsets, entries are image-relative 32-bit code offsets. For legacy
__mod_init_func sections, raw pointer values are reported without applying dyld
fixups, because chained-fixup pointers cannot safely be decoded as file values.
"""
from __future__ import annotations

import argparse
import json
import struct
import zipfile

MH_MAGIC_64 = 0xFEEDFACF
LC_SEGMENT_64 = 0x19
LC_SYMTAB = 0x2
LC_ROUTINES_64 = 0x1A
S_MOD_INIT_FUNC_POINTERS = 0x9
S_INIT_FUNC_OFFSETS = 0x16

META_SECTIONS = {
    "__objc_classlist", "__objc_nlclslist", "__objc_catlist",
    "__objc_nlcatlist", "__objc_protolist", "__swift5_types",
    "__swift5_proto", "__swift5_protos", "__swift5_fieldmd",
    "__swift5_assocty", "__swift5_capture", "__swift5_typeref",
    "__swift5_reflstr", "__constg_swiftt", "__swift5_entry",
    "__swift5_types2",
}
OBJC_POINTER_SECTIONS = {
    "__objc_classlist", "__objc_nlclslist", "__objc_catlist",
    "__objc_nlcatlist", "__objc_protolist",
}


def parse_macho(data: bytes) -> dict | None:
    if len(data) < 32 or struct.unpack_from("<I", data)[0] != MH_MAGIC_64:
        return None
    header = struct.unpack_from("<IiiIIIII", data, 0)
    _, cpu_type, _, file_type, ncmds, _, _, _ = header
    pos = 32
    sections: list[dict] = []
    symtab = None
    routines = []
    for _ in range(ncmds):
        if pos + 8 > len(data):
            break
        command, command_size = struct.unpack_from("<II", data, pos)
        if command_size < 8 or pos + command_size > len(data):
            break
        if command == LC_SEGMENT_64 and command_size >= 72:
            nsects = struct.unpack_from("<I", data, pos + 64)[0]
            section_pos = pos + 72
            for _section in range(nsects):
                if section_pos + 80 > pos + command_size:
                    break
                section_name = data[section_pos:section_pos + 16].split(b"\0", 1)[0].decode("ascii", "replace")
                segment_name = data[section_pos + 16:section_pos + 32].split(b"\0", 1)[0].decode("ascii", "replace")
                address, size, offset, _, _, _, section_flags = struct.unpack_from("<QQIIIII", data, section_pos + 32)
                sections.append({
                    "segment": segment_name, "name": section_name,
                    "address": address, "size": size, "offset": offset,
                    "flags": section_flags, "type": section_flags & 0xFF,
                })
                section_pos += 80
        elif command == LC_SYMTAB and command_size >= 24:
            symtab = struct.unpack_from("<IIII", data, pos + 8)
        elif command == LC_ROUTINES_64 and command_size >= 24:
            routines.append({"init_address": hex(struct.unpack_from("<Q", data, pos + 8)[0])})
        pos += command_size

    symbols: dict[int, list[str]] = {}
    symbol_rows: list[tuple[int, str]] = []
    if symtab:
        symbol_offset, symbol_count, string_offset, string_size = symtab
        if symbol_offset + symbol_count * 16 <= len(data) and string_offset + string_size <= len(data):
            strings = data[string_offset:string_offset + string_size]
            for index in range(symbol_count):
                string_index, _, _, _, value = struct.unpack_from("<IBBHQ", data, symbol_offset + index * 16)
                if value and string_index < len(strings):
                    name = strings[string_index:].split(b"\0", 1)[0].decode("utf-8", "replace")
                    if name:
                        symbols.setdefault(value, []).append(name)
                        symbol_rows.append((value, name))
    symbol_rows.sort()

    initializer_sections = []
    for section in sections:
        if section["type"] not in (S_MOD_INIT_FUNC_POINTERS, S_INIT_FUNC_OFFSETS) and section["name"] not in ("__mod_init_func", "__init_offsets"):
            continue
        entries = []
        start = section["offset"]
        end = start + section["size"]
        if start <= len(data) and end <= len(data):
            raw = data[start:end]
            if section["type"] == S_INIT_FUNC_OFFSETS or section["name"] == "__init_offsets":
                for offset in range(0, len(raw) - 3, 4):
                    relative = struct.unpack_from("<I", raw, offset)[0]
                    previous = [item for item in symbol_rows if item[0] <= relative]
                    nearest = None
                    if previous:
                        symbol_address, symbol_name = previous[-1]
                        nearest = {
                            "address": hex(symbol_address), "name": symbol_name,
                            "distance_bytes": relative - symbol_address,
                        }
                    entries.append({
                        "image_relative_offset": hex(relative),
                        "exact_symbols": symbols.get(relative, []),
                        "nearest_preceding_symbol": nearest,
                    })
            else:
                for offset in range(0, len(raw) - 7, 8):
                    pointer = struct.unpack_from("<Q", raw, offset)[0]
                    entries.append({
                        "raw_pointer": hex(pointer),
                        "note": "not rebased; chained-fixup decoding is not performed",
                    })
        initializer_sections.append({
            "segment": section["segment"], "name": section["name"],
            "size_bytes": section["size"], "section_type": hex(section["type"]),
            "entry_count": len(entries), "entries": entries,
        })

    metadata_sections = []
    for section in sections:
        if section["name"] in META_SECTIONS:
            slot_count = section["size"] // 8 if section["name"] in OBJC_POINTER_SECTIONS else None
            metadata_sections.append({
                "segment": section["segment"], "name": section["name"],
                "size_bytes": section["size"], "pointer_slots_estimate": slot_count,
            })
    return {
        "cpu_type": cpu_type, "file_type": file_type,
        "initializer_sections": initializer_sections,
        "routines64": routines, "metadata_sections": metadata_sections,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", help="Path to a privately held IPA")
    parser.add_argument("--all-binaries", action="store_true", help="Inspect every thin 64-bit Mach-O entry")
    parser.add_argument("--json", dest="json_path", help="Write the report as JSON")
    args = parser.parse_args()
    targets = {
        "Payload/ChatGPT.app/ChatGPT",
        "Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT",
        "Payload/ChatGPT.app/Frameworks/OpenAIXPlat.framework/OpenAIXPlat",
    }
    report = {
        "scope": "Static section inventory only. No code execution, dyld fixups, or runtime tracing.",
        "binaries": [],
    }
    with zipfile.ZipFile(args.ipa) as archive:
        for name in archive.namelist():
            if name.endswith("/") or (not args.all_binaries and name not in targets):
                continue
            try:
                data = archive.read(name)
            except (KeyError, OSError, RuntimeError):
                continue
            result = parse_macho(data)
            if result is not None:
                report["binaries"].append({"path": name, "size_bytes": len(data), **result})

    for binary in report["binaries"]:
        print(f"\n{binary['path']}")
        if not binary["initializer_sections"]:
            print("  No recognized static-initializer section")
        for section in binary["initializer_sections"]:
            print(f"  {section['segment']},{section['name']}: {section['entry_count']} entries")
            for entry in section["entries"]:
                print("    " + json.dumps(entry, ensure_ascii=False))
        for section in binary["metadata_sections"]:
            estimate = section["pointer_slots_estimate"]
            suffix = f"; pointer-slot estimate={estimate}" if estimate is not None else ""
            print(f"  metadata {section['name']}: {section['size_bytes']} bytes{suffix}")
    if args.json_path:
        with open(args.json_path, "w", encoding="utf-8") as output:
            json.dump(report, output, indent=2)
            output.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
