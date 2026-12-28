#!/usr/bin/env python3
"""Find aligned raw pointer-sized references to selected Mach-O function addresses.

This is a candidate generator only: chained fixups, pointer authentication, relative
pointers, and instruction-encoded references are not decoded here.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def find_raw_references(binary: bytes, targets: list[int]):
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
                rows.append({
                    "target_address": hex(target),
                    "pointer_width": width,
                    "file_offset": hex(offset),
                    "alignment": width,
                    "raw_bytes": needle.hex(),
                })
    rows.sort(key=lambda row: (int(row["target_address"], 16),
                               int(row["file_offset"], 16), row["pointer_width"]))
    return {
        "target_count": len(set(targets)),
        "raw_reference_count": len(rows),
        "scan_semantics": "aligned_raw_little_endian_absolute_values",
        "limitations": [
            "does_not_decode_chained_fixups",
            "does_not_decode_pointer_authentication",
            "does_not_decode_relative_or_compressed_pointers",
            "does_not_map_file_offsets_to_vm_addresses",
            "a_hit_is_only_a_raw_byte_candidate_not_a_proven_reference",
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
