#!/usr/bin/env python3
"""Find aligned raw pointer-sized references to selected Mach-O function addresses.

This is a candidate generator only: chained fixups, pointer authentication, relative
pointers, and instruction-encoded references are not decoded here.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def parse_macho_file_ranges(binary: bytes):
    """Return file-backed segment/section ranges for a thin 64-bit Mach-O."""
    import struct

    if len(binary) < 32 or binary[:4] != b"\xcf\xfa\xed\xfe":
        return {"supported": False, "reason": "not_thin_little_endian_macho64", "ranges": []}
    ncmds = struct.unpack_from("<I", binary, 16)[0]
    offset = 32
    ranges = []
    for _ in range(ncmds):
        if offset + 8 > len(binary):
            return {"supported": False, "reason": "truncated_load_command", "ranges": []}
        cmd, cmdsize = struct.unpack_from("<II", binary, offset)
        if cmdsize < 8 or offset + cmdsize > len(binary):
            return {"supported": False, "reason": "invalid_load_command_size", "ranges": []}
        if cmd == 0x19 and cmdsize >= 72:  # LC_SEGMENT_64
            segname = binary[offset + 8:offset + 24].split(b"\0", 1)[0].decode("utf-8", "replace")
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", binary, offset + 24)
            nsects = struct.unpack_from("<I", binary, offset + 64)[0]
            ranges.append({
                "kind": "segment", "name": segname, "file_start": fileoff,
                "file_end": fileoff + filesize, "vm_start": vmaddr,
                "vm_end": vmaddr + vmsize,
            })
            section_offset = offset + 72
            for index in range(nsects):
                pos = section_offset + index * 80
                if pos + 80 > offset + cmdsize:
                    break
                sectname = binary[pos:pos + 16].split(b"\0", 1)[0].decode("utf-8", "replace")
                secseg = binary[pos + 16:pos + 32].split(b"\0", 1)[0].decode("utf-8", "replace")
                addr, size = struct.unpack_from("<QQ", binary, pos + 32)
                file_offset = struct.unpack_from("<I", binary, pos + 48)[0]
                # S_ZEROFILL and its variants have no bytes in the file.
                flags = struct.unpack_from("<I", binary, pos + 64)[0]
                section_type = flags & 0xff
                if section_type not in (1, 0x0c, 0x12) and size:
                    ranges.append({
                        "kind": "section", "name": f"{secseg},{sectname}",
                        "file_start": file_offset, "file_end": file_offset + size,
                        "vm_start": addr, "vm_end": addr + size,
                    })
        offset += cmdsize
    return {"supported": True, "reason": None, "ranges": ranges}


def map_file_offset(file_offset: int, ranges: list[dict]):
    matches = []
    for item in ranges:
        if item["file_start"] <= file_offset < item["file_end"]:
            matches.append({
                "kind": item["kind"], "name": item["name"],
                "vm_address": hex(item["vm_start"] + file_offset - item["file_start"]),
                "range_file_start": hex(item["file_start"]),
                "range_file_end": hex(item["file_end"]),
            })
    return matches


def classify_raw_candidate(mappings: list[dict]):
    """Classify by container section without claiming pointer semantics."""
    sections = [item["name"] for item in mappings if item["kind"] == "section"]
    if any(name.endswith(",__unwind_info") for name in sections):
        return "unwind_metadata_candidate_not_function_pointer_evidence"
    if any(name.endswith(",__text") for name in sections):
        return "executable_section_raw_match_requires_instruction_validation"
    if sections:
        return "non_executable_section_raw_match_unproven_pointer"
    return "unmapped_raw_candidate_unclassified"


def find_raw_references(binary: bytes, targets: list[int]):
    macho_ranges = parse_macho_file_ranges(binary)
    rows = []
    seen = set()
    wide_spans = []
    for target in sorted(set(targets)):
        if target < 1 << 64:
            needle64 = target.to_bytes(8, "little")
            start64 = 0
            while True:
                offset64 = binary.find(needle64, start64)
                if offset64 < 0:
                    break
                start64 = offset64 + 1
                if offset64 % 8 == 0:
                    wide_spans.append((offset64, offset64 + 8))
        for width in (8, 4):
            if target >= 1 << (width * 8):
                continue
            needle = target.to_bytes(width, "little")
            start = 0
            while True:
                offset = binary.find(needle, start)
                if offset < 0:
                    break
                start = offset + 1
                if offset % width:
                    continue
                if width == 4 and any(left <= offset < right for left, right in wide_spans):
                    continue
                key = (target, width, offset)
                if key in seen:
                    continue
                seen.add(key)
                mappings = map_file_offset(offset, macho_ranges["ranges"]) if macho_ranges["supported"] else []
                rows.append({
                    "target_address": hex(target),
                    "pointer_width": width,
                    "file_offset": hex(offset),
                    "alignment": width,
                    "raw_bytes": needle.hex(),
                    "file_mappings": mappings,
                    "candidate_classification": classify_raw_candidate(mappings),
                })
    rows.sort(key=lambda row: (int(row["target_address"], 16),
                               int(row["file_offset"], 16), row["pointer_width"]))
    return {
        "target_count": len(set(targets)),
        "raw_reference_count": len(rows),
        "scan_semantics": "aligned_raw_little_endian_absolute_values",
        "macho_file_mapping_supported": macho_ranges["supported"],
        "macho_file_mapping_reason": macho_ranges["reason"],
        "limitations": [
            "does_not_decode_chained_fixups",
            "does_not_decode_pointer_authentication",
            "does_not_decode_relative_or_compressed_pointers",
            "maps_file_offsets_only_for_supported_thin_little_endian_macho64",
            "a_hit_is_only_a_raw_byte_candidate_not_a_proven_reference",
            "section_based_classification_does_not_prove_pointer_semantics",
        ],
        "references": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("macho", type=Path)
    parser.add_argument("--targets-json", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.targets_json.read_text(encoding="utf-8"))
    targets = []
    for value in data.get("targets", []):
        targets.append(int(value, 16) if isinstance(value, str) else int(value))
    result = find_raw_references(args.macho.read_bytes(), targets)
    args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Targets: {result['target_count']}; aligned raw references: {result['raw_reference_count']}")
    for row in result["references"][:80]:
        print(f"  {row['target_address']} <- file+{row['file_offset']} ({row['pointer_width']}-byte)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
