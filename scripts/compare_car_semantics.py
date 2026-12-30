#!/usr/bin/env python3
"""Compare CoreUI catalog semantics while ignoring rebuild-only storage differences."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def normalize_catalog(data: dict[str, Any]) -> dict[str, Any]:
    result = json.loads(json.dumps(data))
    # scar reconstructs the BOM, so block indexes/offsets are not rendition semantics.
    result.pop("bom", None)
    for rendition in result.get("renditions", []):
        csi = rendition.get("csi", {})
        # LZFSE re-encoding can change compressed sizes without changing decoded SVG.
        csi.pop("bitmap_lengths", None)
        csi["tlvs"] = sorted(
            csi.get("tlvs", []),
            key=lambda item: (item.get("type", 0), item.get("name", "")),
        )
        payload = csi.get("payload")
        if isinstance(payload, dict):
            payload.pop("length", None)
            payload.pop("declared_length", None)
    return result


def compare_catalogs(original_path: str, rebuilt_path: str) -> dict[str, Any]:
    original = json.loads(Path(original_path).read_text(encoding="utf-8"))
    rebuilt = json.loads(Path(rebuilt_path).read_text(encoding="utf-8"))
    left = normalize_catalog(original)
    right = normalize_catalog(rebuilt)
    summary = {
        "original_rendition_count": len(original.get("renditions", [])),
        "rebuilt_rendition_count": len(rebuilt.get("renditions", [])),
        "original_header_rendition_count": original.get("header", {}).get("rendition_count"),
        "rebuilt_header_rendition_count": rebuilt.get("header", {}).get("rendition_count"),
        "semantic_metadata_equal": left == right,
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
