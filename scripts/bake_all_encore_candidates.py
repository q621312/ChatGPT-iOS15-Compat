#!/usr/bin/env python3
"""Bake every SVG that matches Encore's supported transform subset in one catalog."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

try:
    from .encore_svg_baker import bake_svg
except ImportError:  # direct execution from scripts/
    from encore_svg_baker import bake_svg

DATA_NAME = re.compile(r"^(\d+)-(.+)\.svg$")


def bake_all_candidates(data_dir: str, raw_manifest_path: str, expected_count: int) -> dict[str, Any]:
    root = Path(data_dir)
    raw_manifest = json.loads(Path(raw_manifest_path).read_text(encoding="utf-8"))
    rows_by_index = {
        int(row["index"]): row
        for row in raw_manifest.get("files", [])
        if row.get("file")
    }
    status_counts: Counter[str] = Counter()
    modified = []
    total_svg_count = 0
    for path in sorted(root.glob("*.svg")):
        total_svg_count += 1
        match = DATA_NAME.match(path.name)
        if not match:
            raise ValueError(f"unexpected scar SVG filename format: {path.name}")
        index = int(match.group(1))
        original = path.read_bytes()
        baked, status = bake_svg(original)
        status_counts[status] += 1
        if baked is None:
            continue
        row = rows_by_index.get(index)
        if row is None:
            raise ValueError(f"no carfile raw-manifest entry for baked SVG {path.name}")
        path.write_bytes(baked)
        modified.append({
            "index": index,
            "scar_file": path.name,
            "carfile_file": row["file"],
        })
    if len(modified) != expected_count:
        raise ValueError(
            f"expected {expected_count} Encore-supported SVGs, baked {len(modified)}; "
            f"status_counts={dict(status_counts)}"
        )
    expected_files = [row["carfile_file"] for row in modified]
    if len(set(expected_files)) != len(expected_files):
        raise ValueError("duplicate carfile filenames in baked rendition set")
    return {
        "total_svg_count": total_svg_count,
        "expected_count": expected_count,
        "baked_count": len(modified),
        "status_counts": dict(sorted(status_counts.items())),
        "expected_changed_files": sorted(expected_files),
        "modified_files": modified,
        "scope": "all SVGs matching Encore's supported transform subset in this catalog",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir")
    parser.add_argument("raw_manifest")
    parser.add_argument("--expected-count", required=True, type=int)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    report = bake_all_candidates(args.data_dir, args.raw_manifest, args.expected_count)
    Path(args.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f'Baked {report["baked_count"]}/{report["expected_count"]} '
        f'of {report["total_svg_count"]} SVGs'
    )
    print(json.dumps(report["status_counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
