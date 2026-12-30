#!/usr/bin/env python3
"""Read-only inventory of fonts, plist font registration and compiled assets in an IPA."""
from __future__ import annotations

import argparse
import json
import plistlib
import zipfile
from pathlib import PurePosixPath
from typing import Any

FONT_SUFFIXES = {".ttf", ".otf", ".ttc", ".woff", ".woff2"}


def inventory(ipa_path: str) -> dict[str, Any]:
    """Inspect archive paths and Info.plists; does not decode Assets.car payloads."""
    with zipfile.ZipFile(ipa_path) as archive:
        bad_member = archive.testzip()
        if bad_member:
            raise ValueError(f"corrupt ZIP member: {bad_member}")
        names = sorted(n for n in archive.namelist() if not n.endswith("/"))
        font_files = [n for n in names if PurePosixPath(n).suffix.lower() in FONT_SUFFIXES]
        asset_catalogs = [n for n in names if PurePosixPath(n).name == "Assets.car"]
        loose_svgs = [n for n in names if PurePosixPath(n).suffix.lower() == ".svg"]
        plist_rows = []
        for name in names:
            if PurePosixPath(name).name != "Info.plist":
                continue
            try:
                data = plistlib.loads(archive.read(name))
            except Exception as exc:
                plist_rows.append({"path": name, "parse_error": str(exc)})
                continue
            if not isinstance(data, dict):
                plist_rows.append({"path": name, "parse_error": "plist root is not a dictionary"})
                continue
            keys = [key for key in ("UIAppFonts", "ATSApplicationFontsPath") if key in data]
            plist_rows.append({
                "path": name,
                "bundle_id": data.get("CFBundleIdentifier"),
                "minimum_os": data.get("MinimumOSVersion"),
                "font_registration_keys": keys,
                "ui_app_fonts": data.get("UIAppFonts") if "UIAppFonts" in data else None,
                "ats_fonts_path": data.get("ATSApplicationFontsPath") if "ATSApplicationFontsPath" in data else None,
            })
        return {
            "archive": {"entry_count": len(names), "zip_test": "passed"},
            "font_files": font_files,
            "font_file_count": len(font_files),
            "asset_catalogs": asset_catalogs,
            "asset_catalog_count": len(asset_catalogs),
            "loose_svg_files": loose_svgs,
            "loose_svg_count": len(loose_svgs),
            "plists": plist_rows,
            "plists_with_font_registration": [
                row["path"] for row in plist_rows if row.get("font_registration_keys")
            ],
            "limitations": [
                "Assets.car files are counted but not decoded.",
                "Absence of plist font-registration keys does not rule out runtime font registration or system-font fallback.",
                "Loose SVG files do not represent SVG renditions compiled inside Assets.car.",
            ],
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", help="input IPA (read-only)")
    parser.add_argument("--json", dest="json_path", help="write full inventory as JSON")
    args = parser.parse_args()
    result = inventory(args.ipa)
    output = json.dumps(result, indent=2, sort_keys=True)
    if args.json_path:
        with open(args.json_path, "w", encoding="utf-8") as stream:
            stream.write(output + "\\n")
    print(f"ZIP: {result['archive']['zip_test']} ({result['archive']['entry_count']} files)")
    print(f"Fonts: {result['font_file_count']}; Assets.car: {result['asset_catalog_count']}; loose SVG: {result['loose_svg_count']}")
    print("Plists registering fonts: " + str(len(result["plists_with_font_registration"])))
    for path in result["font_files"]:
        print("  font: " + path)
    for path in result["plists_with_font_registration"]:
        print("  registration: " + path)


if __name__ == "__main__":
    main()
