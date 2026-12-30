#!/usr/bin/env python3
"""Compare CoreUI catalog semantics while ignoring rebuild-only storage differences."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def normalize_catalog(data: dict[str, Any]) -> dict[str, Any]:
    result = json.loads(json.dumps(data))
    result.pop("bom", None)
    for rendition in result.get("renditions", []):
        csi = rendition.get("csi", {})
        csi.pop("bitmap_lengths", None)
        for tlv in csi.get("tlvs", []):
            linked_key = tlv.get("linked_key")
            if isinstance(linked_key, list):
                # Internal Link TLVs encode a typed key/value set; order is not
                # part of the linked rendition identity. The hex field duplicates
                # that data in serialized order, so compare the parsed fields.
                tlv["linked_key"] = sorted(
                    linked_key,
                    key=lambda item: (item.get("type", 0), item.get("value", 0)),
                )
                if tlv.get("type") == 1010:
                    tlv.pop("hex", None)
        csi["tlvs"] = sorted(
            csi.get("tlvs", []),
            key=lambda item: (item.get("type", 0), item.get("name", "")),
        )
        payload = csi.get("payload")
        if isinstance(payload, dict):
            payload.pop("length", None)
            payload.pop("declared_length", None)
    return result


def _rendition_identity(row: dict[str, Any], index: int) -> str:
    name = row.get("asset_name") or row.get("csi", {}).get("name") or "unnamed"
    key = json.dumps(row.get("key", []), sort_keys=True, separators=(",", ":"))
    return f"{index}:{name}:{key}"


def compare_catalogs(original_path: str, rebuilt_path: str) -> dict[str, Any]:
    original = json.loads(Path(original_path).read_text(encoding="utf-8"))
    rebuilt = json.loads(Path(rebuilt_path).read_text(encoding="utf-8"))
    left = normalize_catalog(original)
    right = normalize_catalog(rebuilt)
    changed_sections = [key for key in sorted(set(left) | set(right)) if left.get(key) != right.get(key)]
    changed_renditions = []
    left_rows, right_rows = left.get("renditions", []), right.get("renditions", [])
    target_names = {
        "OpenAI/Symbols/codex", "OpenAI/Symbols/dot-blossie",
        "OpenAI/Symbols/microphone", "OpenAI/Symbols/square-and-pencil",
        "OpenAI/Symbols/voice",
    }
    target_differences = []
    for index, (a, b) in enumerate(zip(left_rows, right_rows)):
        if a != b:
            identity = _rendition_identity(a, index)
            detail = {
                "identity": identity,
                "different_top_level_fields": [
                    key for key in sorted(set(a) | set(b)) if a.get(key) != b.get(key)
                ],
                "different_csi_fields": [
                    key for key in sorted(set(a.get("csi", {})) | set(b.get("csi", {})))
                    if a.get("csi", {}).get(key) != b.get("csi", {}).get(key)
                ],
            }
            if len(changed_renditions) < 12:
                detail["original_tlvs"] = a.get("csi", {}).get("tlvs", [])
                detail["rebuilt_tlvs"] = b.get("csi", {}).get("tlvs", [])
                changed_renditions.append(detail)
            name = a.get("asset_name") or a.get("csi", {}).get("name") or ""
            if name in target_names:
                target_differences.append(identity)
    changed_rendition_count = sum(
        1 for a, b in zip(left_rows, right_rows) if a != b
    )
    summary = {
        "original_rendition_count": len(original.get("renditions", [])),
        "rebuilt_rendition_count": len(rebuilt.get("renditions", [])),
        "original_header_rendition_count": original.get("header", {}).get("rendition_count"),
        "rebuilt_header_rendition_count": rebuilt.get("header", {}).get("rendition_count"),
        "semantic_metadata_equal": left == right,
        "changed_sections": changed_sections,
        "changed_rendition_count": changed_rendition_count,
        "target_symbol_changed_renditions": target_differences,
        "first_changed_renditions": changed_renditions,
        "normalizations": [
            "BOM storage offsets and block table",
            "TLV ordering (sorted by type/name)",
            "compressed bitmap/payload lengths (decoded SVG payloads are compared separately)",
        ],
    }
    if summary["original_rendition_count"] != summary["rebuilt_rendition_count"]:
        summary["semantic_metadata_equal"] = False
    if summary["original_header_rendition_count"] != summary["rebuilt_header_rendition_count"]:
        summary["semantic_metadata_equal"] = False
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original")
    parser.add_argument("rebuilt")
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    result = compare_catalogs(args.original, args.rebuilt)
    Path(args.report).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["semantic_metadata_equal"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
