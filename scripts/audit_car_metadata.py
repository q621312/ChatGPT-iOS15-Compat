#!/usr/bin/env python3
"""Summarize CoreUI catalog versions and selected ChatGPT symbol renditions."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

TARGET_SYMBOLS = (
    "OpenAI/Symbols/codex",
    "OpenAI/Symbols/dot-blossie",
    "OpenAI/Symbols/microphone",
    "OpenAI/Symbols/square-and-pencil",
    "OpenAI/Symbols/voice",
)


def _attribute_map(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {item.get("name"): item.get("value") for item in items}


def audit_metadata(root: str) -> dict[str, Any]:
    base = Path(root)
    catalog_paths = sorted(base.rglob("catalog.json"))
    coreui_versions: Counter[str] = Counter()
    deployment_versions: Counter[str] = Counter()
    catalog_rows = []
    symbol_rows = []
    for path in catalog_paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        header = data.get("header", {})
        extended = data.get("extended_metadata", {})
        coreui = str(header.get("coreui_version", "unknown"))
        deployment = str(extended.get("deployment_platform_version", "unknown"))
        coreui_versions[coreui] += 1
        deployment_versions[deployment] += 1
        catalog_rows.append({
            "catalog": path.relative_to(base).as_posix(),
            "coreui_version": coreui,
            "deployment_platform": extended.get("deployment_platform"),
            "deployment_platform_version": deployment,
            "rendition_count": header.get("rendition_count"),
        })
        facets = {
            facet.get("name"): _attribute_map(facet.get("attributes", []))
            for facet in data.get("facets", [])
        }
        renditions = data.get("renditions", [])
        for symbol in TARGET_SYMBOLS:
            facet = facets.get(symbol)
            if not facet or "Identifier" not in facet:
                continue
            identifier = facet["Identifier"]
            matched = []
            for rendition in renditions:
                key = _attribute_map(rendition.get("key", []))
                if key.get("Identifier") != identifier:
                    continue
                csi = rendition.get("csi", {})
                flags = csi.get("flags", {})
                matched.append({
                    "deployment_target_value": key.get("Deployment Target"),
                    "scale": key.get("Scale"),
                    "appearance": key.get("Theme Appearance"),
                    "layout_id": csi.get("layout"),
                    "layout_name_reported_by_parser": csi.get("layout_name"),
                    "pixel_format": csi.get("pixel_format"),
                    "width": csi.get("width"),
                    "height": csi.get("height"),
                    "vector_based": flags.get("vector_based"),
                    "preserved_vector_representation": flags.get("preserved_vector_representation"),
                })
            if matched:
                layout_counts = Counter(
                    (
                        str(row["layout_id"]),
                        str(row["layout_name_reported_by_parser"]),
                        str(row["pixel_format"]),
                        str(row["deployment_target_value"]),
                    )
                    for row in matched
                )
                symbol_rows.append({
                    "catalog": path.relative_to(base).as_posix(),
                    "symbol": symbol,
                    "identifier": identifier,
                    "coreui_version": coreui,
                    "deployment_platform_version": deployment,
                    "rendition_count": len(matched),
                    "layout_counts": [
                        {
                            "layout_id": int(key[0]) if key[0].isdigit() else key[0],
                            "layout_name_reported_by_parser": key[1],
                            "pixel_format": key[2],
                            "deployment_target_value": int(key[3]) if key[3].isdigit() else key[3],
                            "count": count,
                        }
                        for key, count in sorted(layout_counts.items())
                    ],
                    "renditions": matched,
                })
    return {
        "catalog_count": len(catalog_rows),
        "coreui_version_counts": dict(sorted(coreui_versions.items())),
        "deployment_platform_version_counts": dict(sorted(deployment_versions.items())),
        "catalogs": catalog_rows,
        "target_symbols": symbol_rows,
        "interpretation_limits": [
            "Deployment Target rendition-key values are reported as raw enum values; this tool does not map them to an OS release.",
            "A vector-glyph rendition or internal-reference fallback does not prove which rendition an iOS runtime selects.",
            "Catalog metadata alone does not prove that a rendition fails on a specific iOS version.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata_directory")
    parser.add_argument("--json", dest="json_path")
    args = parser.parse_args()
    result = audit_metadata(args.metadata_directory)
    output = json.dumps(result, indent=2, sort_keys=True)
    if args.json_path:
        Path(args.json_path).write_text(output + "\n", encoding="utf-8")
    print(f"Catalogs: {result['catalog_count']}")
    print(f"CoreUI versions: {result['coreui_version_counts']}")
    print(f"Deployment platform versions: {result['deployment_platform_version_counts']}")
    for row in result["target_symbols"]:
        print(f"{row['symbol']}: {row['rendition_count']} renditions in {row['catalog']}")


if __name__ == "__main__":
    main()
