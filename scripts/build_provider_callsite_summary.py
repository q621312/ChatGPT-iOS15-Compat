#!/usr/bin/env python3
"""Join per-symbol direct BL callsite counts to provider-specific fixup evidence.

This is a static cross-reference only. A zero count does not rule out indirect,
metadata, witness-table, async, or dynamically dispatched use.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict


def build_summary(matrix: dict, callsites: dict) -> dict:
    if not isinstance(matrix.get("targets"), dict):
        raise ValueError("provider matrix is missing targets")
    if not isinstance(callsites.get("images"), list):
        raise ValueError("callsite inventory is missing images")

    image_calls = {}
    image_stubs = {}
    for image in callsites["images"]:
        path = image.get("image_path")
        if not path:
            continue
        image_calls[path] = image.get("symbol_call_counts", {})
        image_stubs[path] = image.get("symbol_stub_counts", {})

    targets = {}
    for target_name, target in matrix["targets"].items():
        symbols = []
        total_calls = 0
        symbols_with_calls = 0
        for entry in target.get("symbols", []):
            name = entry.get("mangled_name")
            if not name:
                continue
            paths = sorted({slot.get("image_path") for slot in entry.get("slots", [])
                            if slot.get("image_path")})
            by_image = []
            call_count = 0
            stub_count = 0
            for path in paths:
                calls = int(image_calls.get(path, {}).get(name, 0))
                stubs = int(image_stubs.get(path, {}).get(name, 0))
                if calls or stubs:
                    by_image.append({"image_path": path, "direct_bl_call_count": calls,
                                     "symbol_stub_count": stubs})
                call_count += calls
                stub_count += stubs
            total_calls += call_count
            if call_count:
                symbols_with_calls += 1
            symbols.append({
                "mangled_name": name,
                "symbol_kind": entry.get("symbol_kind", "unknown"),
                "policy_disposition": entry.get("policy_disposition", "unclassified"),
                "slot_count": entry.get("slot_count", 0),
                "strong_import_count": entry.get("strong_import_count", 0),
                "weak_import_count": entry.get("weak_import_count", 0),
                "direct_bl_call_count": call_count,
                "symbol_stub_count": stub_count,
                "images_with_stub_or_direct_call": by_image,
                "runtime_reachability": "not_established",
            })
        symbols.sort(key=lambda x: (-x["direct_bl_call_count"], x["mangled_name"]))
        targets[target_name] = {
            "provider_slot_count": target.get("provider_slot_count", 0),
            "provider_symbol_count": target.get("provider_symbol_count", len(symbols)),
            "symbols_with_direct_bl_calls": symbols_with_calls,
            "direct_bl_call_count": total_calls,
            "symbols": symbols,
        }

    return {
        "schema_version": 1,
        "scope": "provider fixup symbols joined to direct ARM64 BL-to-symbol-stub counts",
        "source_callsite_schema_version": callsites.get("schema_version"),
        "source_provider_matrix_schema_version": matrix.get("schema_version"),
        "source_images_scanned": callsites.get("images_scanned", 0),
        "source_direct_bl_call_count": callsites.get("direct_bl_call_count", 0),
        "binary_mutated": False,
        "runtime_reachability_inferred": False,
        "safety": {
            "zero_direct_bl_count_does_not_mean_unused": True,
            "indirect_calls_unresolved": True,
            "swift_metadata_and_witness_dispatch_unresolved": True,
            "feature_gate_dominance_unproven": True,
            "redirects_authorized": 0,
            "stubs_authorized": 0,
        },
        "targets": targets,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", required=True)
    parser.add_argument("--callsites", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    with open(args.matrix, encoding="utf-8") as stream:
        matrix = json.load(stream)
    with open(args.callsites, encoding="utf-8") as stream:
        callsites = json.load(stream)
    report = build_summary(matrix, callsites)
    with open(args.output, "w", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(json.dumps({
        "source_images_scanned": report["source_images_scanned"],
        "source_direct_bl_call_count": report["source_direct_bl_call_count"],
        "targets": {
            name: {
                "provider_slot_count": row["provider_slot_count"],
                "provider_symbol_count": row["provider_symbol_count"],
                "symbols_with_direct_bl_calls": row["symbols_with_direct_bl_calls"],
                "direct_bl_call_count": row["direct_bl_call_count"],
            } for name, row in report["targets"].items()
        },
        "binary_mutated": False,
        "runtime_reachability_inferred": False,
    }, indent=2))


if __name__ == "__main__":
    main()
