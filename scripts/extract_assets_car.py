#!/usr/bin/env python3
"""Safely extract every Assets.car from an IPA and write a SHA-256 manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any


def extract_catalogs(ipa_path: str, output_dir: str) -> dict[str, Any]:
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    rows = []
    with zipfile.ZipFile(ipa_path) as archive:
        bad = archive.testzip()
        if bad:
            raise ValueError(f"corrupt ZIP member: {bad}")
        names = sorted(
            name for name in archive.namelist()
            if PurePosixPath(name).name == "Assets.car" and not name.endswith("/")
        )
        for name in names:
            member = PurePosixPath(name)
            if member.is_absolute() or ".." in member.parts:
                raise ValueError(f"unsafe archive path: {name}")
            destination = root.joinpath(*member.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            size = 0
            with archive.open(name) as source, destination.open("wb") as target:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    target.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
            rows.append({
                "archive_path": name,
                "output_path": destination.relative_to(root).as_posix(),
                "size_bytes": size,
                "sha256": digest.hexdigest(),
            })
    manifest = {
        "ipa": Path(ipa_path).name,
        "catalog_count": len(rows),
        "catalogs": rows,
        "limitations": [
            "This tool extracts Assets.car byte-for-byte; it does not decode CoreUI renditions.",
            "Catalog decoding and SVG extraction are performed by the separate pinned carfile-go workflow.",
        ],
    }
    (root / "assets-car-manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa")
    parser.add_argument("output_dir")
    args = parser.parse_args()
    result = extract_catalogs(args.ipa, args.output_dir)
    print(f"Extracted {result['catalog_count']} Assets.car files")
    for row in result["catalogs"]:
        print(f"{row['size_bytes']:>10}  {row['sha256']}  {row['archive_path']}")


if __name__ == "__main__":
    main()
