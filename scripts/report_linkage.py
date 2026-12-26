#!/usr/bin/env python3
"""Report strong/weak Mach-O dependencies for the ChatGPT app and core framework.

Run against a privately held IPA. No binary is modified or uploaded.
"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
import sys

from inspect_macho import inventory

TARGETS = {
    "Payload/ChatGPT.app/ChatGPT": "main executable",
    "Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT": "ChatGPT.framework",
}
FOCUS = (
    "AppIntents.framework/AppIntents",
    "ActivityKit.framework/ActivityKit",
    "FinanceKit.framework/FinanceKit",
    "MarketplaceKit.framework/MarketplaceKit",
    "libswiftObservation.dylib",
    "AlarmKit.framework/AlarmKit",
    "FoundationModels.framework/FoundationModels",
    "ManagedApp.framework/ManagedApp",
    "PaperKit.framework/PaperKit",
    "Speech.framework/Speech",
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", help="Path to the locally held IPA")
    parser.add_argument("--all", action="store_true", help="Print every dependency")
    parser.add_argument("--all-binaries", action="store_true", help="Audit every Mach-O binary in the IPA, including extensions")
    parser.add_argument("--json", dest="json_path", help="Write machine-readable report")
    args = parser.parse_args()

    try:
        report = inventory(args.ipa)
    except (OSError, ValueError, KeyError) as exc:
        print(f"inventory failed: {exc}", file=sys.stderr)
        return 2

    selected = []
    for binary in report["binaries"]:
        role = TARGETS.get(binary["path"])
        if not role and args.all_binaries:
            role = "embedded binary"
        if not role:
            continue
        for index, slice_info in enumerate(binary["slices"]):
            deps = slice_info.get("dylibs", [])
            counts = collections.Counter(dep["kind"] for dep in deps)
            selected.append({
                "role": role,
                "path": binary["path"],
                "slice_index": index,
                "platform": slice_info.get("platform"),
                "min_os": slice_info.get("min_os"),
                "dependency_counts": dict(sorted(counts.items())),
                "dependencies": deps,
            })

    if not selected:
        print("Could not locate expected main executable/core framework paths.", file=sys.stderr)
        return 1

    print(f"IPA: {Path(args.ipa).name}")
    print(f"Bundle/version: {report['bundle']} / {report['version']} ({report['build']})")
    print(f"Info.plist MinimumOSVersion: {report['plist_minimum_os']}")
    for item in selected:
        print(f"\n[{item['role']}] {item['platform']} min {item['min_os']}")
        print("Load-command counts: " + ", ".join(
            f"{kind}={count}" for kind, count in item["dependency_counts"].items()
        ))
        for dep in item["dependencies"]:
            if not args.all and not any(token in dep["name"] for token in FOCUS):
                continue
            print(f"  {dep['kind']:10} {dep['name']}")

    if args.json_path:
        with open(args.json_path, "w", encoding="utf-8") as output:
            json.dump({
                "bundle": report["bundle"],
                "version": report["version"],
                "build": report["build"],
                "plist_minimum_os": report["plist_minimum_os"],
                "binaries": selected,
            }, output, indent=2)
            output.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
