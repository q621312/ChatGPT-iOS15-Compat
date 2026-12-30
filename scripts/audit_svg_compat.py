#!/usr/bin/env python3
"""Classify loose SVG files in an IPA against Encore-Lite's current SVG hook matcher.

This is a read-only triage tool. It does not rewrite SVG or decode Assets.car.
"""
from __future__ import annotations

import argparse
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from typing import Any

_MATRIX = re.compile(r"^matrix\(\s*([-+0-9.eE]+)[ ,]+([-+0-9.eE]+)[ ,]+([-+0-9.eE]+)[ ,]+([-+0-9.eE]+)[ ,]+([-+0-9.eE]+)[ ,]+([-+0-9.eE]+)\s*\)$")


def classify_svg(data: bytes, path: str = "") -> dict[str, Any]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        return {"path": path, "status": "invalid_svg", "error": str(exc)}
    marker = b"-sfsymbols-" in data
    groups = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] != "g":
            continue
        ident = node.attrib.get("id")
        transform = node.attrib.get("transform")
        if ident == "s" or transform:
            row: dict[str, Any] = {"id": ident, "transform": transform}
            if transform:
                match = _MATRIX.fullmatch(transform)
                if match:
                    values = [float(x) for x in match.groups()]
                    row["matrix"] = values
                    row["axis_aligned_scale_translate"] = abs(values[1]) < 1e-12 and abs(values[2]) < 1e-12
                else:
                    row["matrix"] = None
                    row["axis_aligned_scale_translate"] = False
            groups.append(row)
    exact = any(
        row.get("id") == "s" and row.get("matrix") is not None
        and row.get("axis_aligned_scale_translate")
        for row in groups
    )
    has_s = any(row.get("id") == "s" for row in groups)
    has_transform = any(row.get("transform") for row in groups)
    if marker and exact:
        status = "encore_transform_candidate"
    elif has_s and has_transform:
        status = "encore_group_shape_but_transform_unsupported"
    elif has_transform:
        status = "transformed_group_not_matched_by_encore"
    elif has_s:
        status = "symbol_group_without_transform"
    else:
        status = "no_relevant_group_transform"
    return {
        "path": path,
        "status": status,
        "has_sfsymbols_marker": marker,
        "groups": groups,
        "note": "Classification only; does not prove CoreUI uses this file or that the icon is defective.",
    }


def audit_ipa(path: str) -> dict[str, Any]:
    with zipfile.ZipFile(path) as archive:
        bad = archive.testzip()
        if bad:
            raise ValueError(f"corrupt ZIP member: {bad}")
        results = [
            classify_svg(archive.read(name), name)
            for name in sorted(archive.namelist())
            if name.lower().endswith(".svg") and not name.endswith("/")
        ]
    return {
        "loose_svg_count": len(results),
        "results": results,
        "limitations": [
            "Only loose SVG files in the IPA ZIP are inspected.",
            "SVG renditions embedded in Assets.car are not decoded.",
            "A matcher candidate is not proof that the runtime hook ran or that the asset is displayed.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa")
    parser.add_argument("--json")
    args = parser.parse_args()
    result = audit_ipa(args.ipa)
    output = json.dumps(result, indent=2, sort_keys=True)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as stream:
            stream.write(output + "\n")
    print(f"Loose SVG files: {result['loose_svg_count']}")
    for row in result["results"]:
        print(f"{row['status']}: {row['path']}")
    print("Assets.car decoding: not performed")


if __name__ == "__main__":
    main()
