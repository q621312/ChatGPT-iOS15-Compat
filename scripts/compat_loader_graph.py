#!/usr/bin/env python3
"""Build a read-only per-binary iOS 15/16 loader-risk graph from a private IPA.

This is a load-command inventory, not a dyld simulator. It distinguishes
missing known system dependencies from embedded-framework edges and reports
only direct load-command evidence; it does not infer runtime reachability.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

try:
    from .inspect_macho import inventory
except ImportError:  # direct script execution from the scripts directory
    from inspect_macho import inventory

TARGETS = {
    "iOS 15.0": {
        "AppIntents",
        "ActivityKit",
        "FinanceKit",
        "MarketplaceKit",
        "libswiftObservation.dylib",
    },
    "iOS 16.2": {
        "FinanceKit",
        "MarketplaceKit",
        "libswiftObservation.dylib",
    },
}
REQUIRED_KINDS = {"strong", "reexport", "upward"}


def install_name(dep: str) -> str:
    return dep.rsplit("/", 1)[-1]


def embedded_framework_name(path: str) -> str | None:
    parts = path.split("/")
    for index, part in enumerate(parts[:-1]):
        if part.endswith(".framework"):
            return part[:-10]
    return None


def build_graph(report: dict) -> dict:
    binaries = report.get("binaries", [])
    embedded = {}
    for binary in binaries:
        for item in binary.get("slices", []):
            if item.get("platform") == "iOS":
                framework = embedded_framework_name(binary["path"])
                if framework:
                    embedded[framework] = binary["path"]
                break

    rows = []
    for binary in binaries:
        for index, item in enumerate(binary.get("slices", [])):
            if item.get("platform") != "iOS":
                continue
            deps = item.get("dylibs", [])
            internal_edges = []
            risks = {target: [] for target in TARGETS}
            for dep in deps:
                name = dep.get("name", "")
                leaf = install_name(name)
                kind = dep.get("kind", "unknown")
                framework = embedded_framework_name(name)
                if framework in embedded and embedded[framework] != binary["path"]:
                    resolved = embedded[framework]
                else:
                    resolved = None
                if resolved:
                    internal_edges.append({
                        "dependency": name, "kind": kind,
                        "resolved_embedded_path": resolved,
                    })
                if kind in REQUIRED_KINDS:
                    for target, missing in TARGETS.items():
                        if leaf in missing:
                            risks[target].append({"dependency": name, "kind": kind})
            rows.append({
                "path": binary["path"],
                "slice_index": index,
                "minimum_os": item.get("min_os"),
                "sdk": item.get("sdk"),
                "direct_dependency_count": len(deps),
                "required_modern_dependencies": {
                    target: entries for target, entries in risks.items() if entries
                },
                "embedded_dependency_edges": internal_edges,
            })

    main_path = next((r["path"] for r in rows
                      if r["path"].endswith("/ChatGPT.app/ChatGPT")), None)
    core_path = next((r["path"] for r in rows
                      if r["path"].endswith("/ChatGPT.framework/ChatGPT")), None)
    summaries = {}
    for target in TARGETS:
        affected = [r for r in rows if target in r["required_modern_dependencies"]]
        summaries[target] = {
            "affected_ios_binary_count": len(affected),
            "affected_binaries": [
                {"path": r["path"],
                 "missing_required_dependencies": r["required_modern_dependencies"][target]}
                for r in affected
            ],
            "main_executable_direct_risks": next(
                (r["required_modern_dependencies"].get(target, [])
                 for r in rows if r["path"] == main_path), []),
            "core_framework_direct_risks": next(
                (r["required_modern_dependencies"].get(target, [])
                 for r in rows if r["path"] == core_path), []),
        }
    return {
        "bundle": report.get("bundle"),
        "version": report.get("version"),
        "build": report.get("build"),
        "plist_minimum_os": report.get("plist_minimum_os"),
        "method": "direct Mach-O load commands; known system-framework availability set",
        "limitations": [
            "Not a dyld simulation or device launch test.",
            "A missing strong/reexport/upward dependency is a loader-risk candidate, not a reproduced failure.",
            "Weak and lazy dependencies are not classified as hard loader blockers.",
            "Embedded edges are resolved by install-name basename and may need @rpath/runtime-context confirmation.",
            "Only iOS slices are included; watchOS and other platforms are excluded.",
        ],
        "target_summaries": summaries,
        "ios_binaries": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", help="Path to locally held IPA")
    parser.add_argument("--json", dest="json_path", help="Write JSON graph")
    args = parser.parse_args()
    try:
        report = inventory(args.ipa)
    except (OSError, ValueError, KeyError) as exc:
        print(f"inventory failed: {exc}", file=sys.stderr)
        return 2
    graph = build_graph(report)
    print(f"Bundle/version/build: {graph['bundle']} / {graph['version']} / {graph['build']}")
    print(f"Info.plist MinimumOSVersion: {graph['plist_minimum_os']}")
    for target, summary in graph["target_summaries"].items():
        print(f"\n[{target}] affected iOS binaries: {summary['affected_ios_binary_count']}")
        for binary in summary["affected_binaries"]:
            names = ", ".join(
                f"{d['kind']}:{install_name(d['dependency'])}"
                for d in binary["missing_required_dependencies"])
            print(f"  {binary['path']}: {names}")
    print("\n[iOS binary direct load-command graph]")
    for row in graph["ios_binaries"]:
        print(f"  {row['path']} (min={row['minimum_os']}, deps={row['direct_dependency_count']}, embedded_edges={len(row['embedded_dependency_edges'])})")
    if args.json_path:
        Path(args.json_path).write_text(json.dumps(graph, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
