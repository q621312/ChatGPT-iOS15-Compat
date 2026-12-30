#!/usr/bin/env python3
"""Audit decompressed SVG files exported from CoreUI Assets.car catalogs."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from audit_svg_compat import classify_svg


def audit_directory(root: str) -> dict[str, Any]:
    base = Path(root)
    files = sorted(base.rglob("*.svg"))
    results = [classify_svg(path.read_bytes(), path.relative_to(base).as_posix()) for path in files]
    counts = Counter(row["status"] for row in results)
    return {
        "root": str(base),
        "svg_count": len(results),
        "status_counts": dict(sorted(counts.items())),
        "encore_transform_candidates": [
            row for row in results if row["status"] == "encore_transform_candidate"
        ],
        "results": results,
        "limitations": [
            "Only SVG files already decompressed and exported from Assets.car are inspected.",
            "Matcher-shape classification is not proof that a UI view uses the rendition.",
            "The audit does not modify SVG geometry or claim visual equivalence.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory")
    parser.add_argument("--json", dest="json_path")
    args = parser.parse_args()
    result = audit_directory(args.directory)
    output = json.dumps(result, indent=2, sort_keys=True)
    if args.json_path:
        Path(args.json_path).write_text(output + "\\n", encoding="utf-8")
    print(f"SVG files: {result['svg_count']}")
    print("Statuses:")
    for status, count in result["status_counts"].items():
        print(f"  {status}: {count}")
    print(f"Encore transform candidates: {len(result['encore_transform_candidates'])}")


if __name__ == "__main__":
    main()
