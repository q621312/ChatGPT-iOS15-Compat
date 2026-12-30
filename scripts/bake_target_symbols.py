#!/usr/bin/env python3
"""Bake Encore's supported transform pattern for the five ChatGPT app symbols."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

try:
    from .encore_svg_baker import bake_svg
except ImportError:  # direct execution from scripts/
    from encore_svg_baker import bake_svg

TARGETS = {
    "codex",
    "dot-blossie",
    "microphone",
    "square-and-pencil",
    "voice",
}
DATA_NAME = re.compile(r"^(\d+)-(.+)\.svg$")


def bake_target_symbols(data_dir: str, raw_manifest_path: str, expected_count: int = 45) -> dict[str, Any]:
    data_root = Path(data_dir)
    manifest = json.loads(Path(raw_manifest_path).read_text(encoding="utf-8"))
    rows_by_index = {
        int(row["index"]): row
        for row in manifest.get("files", [])
        if row.get("asset_name", "").startswith("OpenAI/Symbols/")
        and row.get("asset_name", "").rsplit("/", 1)[-1] in TARGETS
        and row.get("file")
    }
    changed = []
    for path in sorted(data_root.glob("*.svg")):
        match = DATA_NAME.match(path.name)
        if not match:
            continue
        index, symbol = int(match.group(1)), match.group(2)
        if symbol not in TARGETS:
            continue
        row = rows_by_index.get(index)
        if row is None:
            raise ValueError(f"no carfile raw-manifest entry for target SVG {path.name}")
        original = path.read_bytes()
        baked, status = bake_svg(original)
        if baked is None or status != "baked":
            raise ValueError(f"{path.name}: expected supported Encore transform, got {status}")
        path.write_bytes(baked)
        changed.append({
            "index": index,
            "symbol": symbol,
            "asset_name": row["asset_name"],
            "scar_file": path.name,
            "carfile_file": row["file"],
        })
    if len(changed) != expected_count:
        raise ValueError(f"expected {expected_count} target SVGs, baked {len(changed)}")
    return {
        "target_symbols": sorted(TARGETS),
        "expected_count": expected_count,
        "baked_count": len(changed),
        "expected_changed_files": sorted(row["carfile_file"] for row in changed),
        "baked": changed,
        "scope": "only the five named OpenAI/Symbols families in the app-level catalog",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir")
    parser.add_argument("raw_manifest")
    parser.add_argument("--expected-count", type=int, default=45)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    report = bake_target_symbols(args.data_dir, args.raw_manifest, args.expected_count)
    Path(args.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f'Baked {report["baked_count"]}/{report["expected_count"]} target SVG renditions')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
