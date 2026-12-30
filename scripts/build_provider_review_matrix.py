#!/usr/bin/env python3
"""Build a conservative per-image/per-symbol provider review matrix.

The input is the read-only fixup-slot inventory emitted by
build_fixup_slot_inventory.py. This tool does not disassemble code and never
infers call-site reachability from an import slot.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def build_matrix(inventories, provider_suffix="AppIntents.framework/AppIntents"):
    result = {
        "schema_version": 1,
        "provider_suffix": provider_suffix,
        "targets": {},
        "safety": {
            "binary_mutated": False,
            "redirects_authorized": 0,
            "stubs_authorized": 0,
            "caller_reachability_inferred": False,
            "callsite_evidence_status": "not_present_in_fixup_inventory",
        },
    }
    for target, inventory in inventories.items():
        symbols = []
        by_image = defaultdict(lambda: {
            "symbol_names": set(), "slot_count": 0, "strong_slots": 0,
            "weak_slots": 0, "symbol_kinds": Counter(), "symbols": [],
        })
        for item in inventory.get("symbols", []):
            provider = item.get("provider", "")
            if not provider.endswith(provider_suffix):
                continue
            name = item.get("mangled_name")
            if not name:
                continue
            entry = {
                "mangled_name": name,
                "symbol_kind": item.get("symbol_kind", "unclassified"),
                "slot_count": int(item.get("slot_count", 0)),
                "strong_import_count": int(item.get("strong_import_count", 0)),
                "weak_import_count": int(item.get("weak_import_count", 0)),
                "implementation_status": item.get("implementation_status", "unknown"),
                "policy_disposition": item.get("dependency_disposition"),
                "caller_evidence": "not_available_from_fixup_inventory",
                "runtime_reachability": "not_established",
                "slots": [],
            }
            for slot in item.get("slots", []):
                slot_record = {
                    key: slot.get(key) for key in (
                        "image_path", "file_offset", "vm_address", "segment",
                        "segment_index", "library_ordinal", "import_index",
                        "slot_source", "slot_kind", "weak_import",
                        "pointer_format", "authenticated", "auth_key",
                        "auth_diversity", "auth_addr_div", "pointer_addend",
                    )
                }
                entry["slots"].append(slot_record)
                image = slot.get("image_path") or "<unknown-image>"
                agg = by_image[image]
                agg["symbol_names"].add(name)
                agg["slot_count"] += 1
                if slot.get("weak_import"):
                    agg["weak_slots"] += 1
                else:
                    agg["strong_slots"] += 1
                agg["symbol_kinds"][entry["symbol_kind"]] += 1
                agg["symbols"].append(name)
            symbols.append(entry)

        images = []
        for image, agg in sorted(by_image.items()):
            images.append({
                "image_path": image,
                "unique_symbols": len(agg["symbol_names"]),
                "slot_count": agg["slot_count"],
                "strong_slots": agg["strong_slots"],
                "weak_slots": agg["weak_slots"],
                "symbol_kind_counts": dict(sorted(agg["symbol_kinds"].items())),
                "symbols": sorted(agg["symbol_names"]),
            })
        symbols.sort(key=lambda x: (
            -x["strong_import_count"], x["symbol_kind"], x["mangled_name"]
        ))
        result["targets"][target] = {
            "source_audit": inventory.get("audit", {}),
            "source_summary": inventory.get("summary", {}),
            "provider_symbol_count": len(symbols),
            "provider_slot_count": sum(x["slot_count"] for x in symbols),
            "images": images,
            "symbols": symbols,
        }
    return result


def render_markdown(matrix):
    lines = [
        "# AppIntents provider review matrix",
        "",
        "Generated from read-only fixup-slot inventories. Import presence is not proof of runtime use.",
        "",
        "**Safety:** no binary mutation; no call-site reachability inferred; no redirects or stubs authorized.",
        "",
    ]
    for target, data in matrix["targets"].items():
        lines += [
            f"## {target}",
            "",
            f"- Unique AppIntents symbols: **{data['provider_symbol_count']}**",
            f"- AppIntents fixup slots: **{data['provider_slot_count']}**",
            "",
            "| Mach-O image | Unique symbols | Slots | Strong | Weak |",
            "|---|---:|---:|---:|---:|",
        ]
        for image in data["images"]:
            lines.append(
                f"| `{image['image_path']}` | {image['unique_symbols']} | "
                f"{image['slot_count']} | {image['strong_slots']} | {image['weak_slots']} |"
            )
        lines += [
            "",
            "### Symbol-level review queue",
            "",
            "| Symbol (mangled) | ABI classification | Strong slots | Weak slots | Caller evidence |",
            "|---|---|---:|---:|---|",
        ]
        for symbol in data["symbols"]:
            lines.append(
                f"| `{symbol['mangled_name']}` | {symbol['symbol_kind']} | "
                f"{symbol['strong_import_count']} | {symbol['weak_import_count']} | "
                "Not present in fixup inventory |"
            )
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ios15", required=True)
    parser.add_argument("--ios16-2", required=True)
    parser.add_argument("--provider-suffix", default="AppIntents.framework/AppIntents")
    parser.add_argument("--json-out", required=True)
    parser.add_argument("--markdown-out", required=True)
    args = parser.parse_args()
    inventories = {
        "ios15": json.loads(Path(args.ios15).read_text(encoding="utf-8")),
        "ios16_2": json.loads(Path(args.ios16_2).read_text(encoding="utf-8")),
    }
    matrix = build_matrix(inventories, args.provider_suffix)
    Path(args.json_out).write_text(json.dumps(matrix, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    Path(args.markdown_out).write_text(render_markdown(matrix), encoding="utf-8")


if __name__ == "__main__":
    main()
