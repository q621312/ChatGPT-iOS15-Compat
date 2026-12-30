#!/usr/bin/env python3
"""Verify that an offline CoreUI SVG edit changes exactly the expected renditions."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compare_directories(original: str, rebuilt: str, expected_changed: str | list[str]) -> dict[str, Any]:
    left_root, right_root = Path(original), Path(rebuilt)
    left = {p.relative_to(left_root).as_posix(): p for p in left_root.rglob("*.svg")}
    right = {p.relative_to(right_root).as_posix(): p for p in right_root.rglob("*.svg")}
    if set(left) != set(right):
        raise ValueError(
            f"SVG rendition set changed: missing={sorted(set(left)-set(right))}, "
            f"added={sorted(set(right)-set(left))}"
        )
    changed = [
        name for name in sorted(left)
        if _hash(left[name]) != _hash(right[name])
    ]
    expected = sorted([expected_changed] if isinstance(expected_changed, str) else expected_changed)
    return {
        "original_svg_count": len(left),
        "rebuilt_svg_count": len(right),
        "changed_svg_files": changed,
        "expected_changed_svgs": expected,
        "exactly_expected_file_changed": changed == expected,
        "changed_sha256": {
            name: {"original": _hash(left[name]), "rebuilt": _hash(right[name])}
            for name in changed
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original")
    parser.add_argument("rebuilt")
    parser.add_argument("--expected-changed", action="append", default=[])
    parser.add_argument("--expected-changed-file")
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    expected = list(args.expected_changed)
    if args.expected_changed_file:
        data = json.loads(Path(args.expected_changed_file).read_text(encoding="utf-8"))
        expected.extend(data.get("expected_changed_files", []))
    if not expected:
        parser.error("provide --expected-changed or --expected-changed-file")
    result = compare_directories(args.original, args.rebuilt, expected)
    Path(args.report).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["exactly_expected_file_changed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
