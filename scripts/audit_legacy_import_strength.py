#!/usr/bin/env python3
"""Summarize strong/weak chained imports and bind sites for legacy-OS blockers.

This is a read-only IPA audit. It does not rewrite Mach-O files or infer that a
strong import is necessarily executed during launch.
"""
from __future__ import annotations

import argparse
import json
import zipfile
from collections import Counter
from pathlib import Path

try:
    from .audit_chained_imports import parse_chained_imports, decode_chained_bind_sites
except ImportError:  # direct script execution from the scripts directory
    from audit_chained_imports import parse_chained_imports, decode_chained_bind_sites

TARGETS = {
    "AppIntents": {"ios15": True, "ios16_2": False},
    "ActivityKit": {"ios15": True, "ios16_2": False},
    "FinanceKit": {"ios15": True, "ios16_2": True},
    "MarketplaceKit": {"ios15": True, "ios16_2": True},
    "libswiftObservation.dylib": {"ios15": True, "ios16_2": True},
}
IMAGES = {
    "main": "Payload/ChatGPT.app/ChatGPT",
    "ChatGPT.framework": "Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT",
    "OpenAIXPlat.framework": "Payload/ChatGPT.app/Frameworks/OpenAIXPlat.framework/OpenAIXPlat",
}


def basename(library: str) -> str:
    return library.rsplit("/", 1)[-1]


def summarize_records(import_records: list[dict], bind_sites: list[dict]) -> dict:
    import_counts = Counter()
    symbols = {}
    for item in import_records:
        name = basename(item["library"])
        if name not in TARGETS:
            continue
        weak = bool(item["weak_import"])
        import_counts[(name, weak)] += 1
        symbols.setdefault((name, weak), []).append(item["symbol"])

    bind_counts = Counter()
    for item in bind_sites:
        name = basename(item["library"])
        if name in TARGETS:
            bind_counts[(name, bool(item["weak_import"]))] += 1

    result = {}
    for name, os_flags in TARGETS.items():
        strong_imports = import_counts[(name, False)]
        weak_imports = import_counts[(name, True)]
        strong_sites = bind_counts[(name, False)]
        weak_sites = bind_counts[(name, True)]
        if not (strong_imports or weak_imports or strong_sites or weak_sites):
            continue
        strong_symbols = sorted(set(symbols.get((name, False), [])))
        weak_symbols = sorted(set(symbols.get((name, True), [])))
        result[name] = {
            "missing_on_ios15": os_flags["ios15"],
            "missing_on_ios16_2": os_flags["ios16_2"],
            "strong_import_records": strong_imports,
            "weak_import_records": weak_imports,
            "strong_bind_sites": strong_sites,
            "weak_bind_sites": weak_sites,
            "unique_strong_symbols": len(strong_symbols),
            "unique_weak_symbols": len(weak_symbols),
            "sample_strong_symbols": strong_symbols[:12],
            "sample_weak_symbols": weak_symbols[:12],
            "interpretation": (
                "strong imports require resolution; weak imports may resolve absent, "
                "but every call path still needs availability-safe handling"
            ),
        }
    return result


def summarize_image(raw: bytes) -> dict:
    imports_result = parse_chained_imports(raw)
    if not imports_result.get("supported"):
        return {"supported": False, "reason": imports_result.get("reason"), "targets": {}}
    bind_result = decode_chained_bind_sites(raw, imports_result["imports"])
    return {
        "supported": True,
        "imports_format": imports_result.get("imports_format"),
        "bind_site_count": bind_result.get("bind_site_count"),
        "unsupported_pointer_formats": bind_result.get("unsupported_pointer_formats", []),
        "invalid_import_ordinal_count": bind_result.get("invalid_import_ordinal_count", 0),
        "targets": summarize_records(imports_result["imports"], bind_result.get("bind_sites", [])),
    }

def audit_ipa(path: Path) -> dict:
    report = {
        "ipa": path.name,
        "scope": "chained import and bind-site strength only; not a dyld emulator or runtime launch proof",
        "images": {},
    }
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        for label, member in IMAGES.items():
            if member not in names:
                report["images"][label] = {"supported": False, "reason": "image_missing_from_ipa"}
                continue
            report["images"][label] = summarize_image(archive.read(member))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    report = audit_ipa(args.ipa)
    print(json.dumps(report, indent=2))
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    valid = all(
        image.get("supported")
        and image.get("invalid_import_ordinal_count", 0) == 0
        and not image.get("unsupported_pointer_formats")
        for image in report["images"].values()
    )
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
