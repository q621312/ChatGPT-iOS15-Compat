#!/usr/bin/env python3
"""Build provider/symbol/slot inventories from ChatGPT xref audit artifacts.

The output is descriptive only. It never infers runtime reachability, ABI
safety, or permission to weak-link or stub a symbol.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def validate_xrefs(document: dict[str, Any], label: str) -> None:
    for key in ("reference_count", "referenced_slot_count", "hits"):
        if key not in document:
            raise ValueError(f"{label}: missing {key}")
    hits = document["hits"]
    if len(hits) != document["reference_count"]:
        raise ValueError(f"{label}: hit count does not match reference_count")
    slots = {hit["slot_vm_address"] for hit in hits}
    if len(slots) != document["referenced_slot_count"]:
        raise ValueError(f"{label}: unique slot count does not match referenced_slot_count")
    for hit in hits:
        for key in ("library", "symbol", "slot_vm_address", "instruction",
                    "function_address", "segment"):
            if key not in hit:
                raise ValueError(f"{label}: hit missing {key}")


def build_inventory(main: dict[str, Any], frameworks: dict[str, Any],
                    policy: dict[str, Any], audit_run: dict[str, Any]) -> dict[str, Any]:
    validate_xrefs(main, "main-xrefs")
    validate_xrefs(frameworks, "framework-xrefs")
    by_provider = {dep["provider"]: dep for dep in policy.get("dependencies", [])}
    images = []

    for image_name, document in (
        ("main_executable", main),
        ("bundled_frameworks", frameworks),
    ):
        grouped: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for hit in document["hits"]:
            grouped[hit["library"]][hit["symbol"]].append(hit)

        for provider, symbols in sorted(grouped.items()):
            dep = by_provider.get(provider)
            symbol_rows = []
            for name, hits in sorted(symbols.items()):
                symbol_rows.append({
                    "name": name,
                    "reference_count": len(hits),
                    "slot_count": len({h["slot_vm_address"] for h in hits}),
                    "slot_vm_addresses": sorted({h["slot_vm_address"] for h in hits}),
                    "instruction_addresses": sorted({h["instruction"] for h in hits}),
                    "function_addresses": sorted({h["function_address"] for h in hits}),
                    "segments": sorted({h["segment"] for h in hits}),
                    "review_status": "requires_symbol_level_abi_and_use_classification",
                    "symbol_policy": (
                        dep.get("symbol_dispositions", {}).get(name)
                        if dep else None
                    ),
                })

            images.append({
                "image_group": image_name,
                "provider": provider,
                "reference_count": sum(len(rows) for rows in symbols.values()),
                "slot_count": len({
                    h["slot_vm_address"]
                    for rows in symbols.values() for h in rows
                }),
                "unique_symbol_count": len(symbols),
                "provider_disposition": dep.get("disposition") if dep else None,
                "implementation_status": (
                    dep.get("implementation_status") if dep
                    else "unclassified_provider"
                ),
                "unmatched_symbol_count": sum(
                    1 for name in symbols
                    if not dep or name not in dep.get("symbol_dispositions", {})
                ),
                "symbols": symbol_rows,
            })

    return {
        "schema_version": 1,
        "baseline": {
            "bundle_id": policy["baseline"]["bundle_id"],
            "version": policy["baseline"]["version"],
            "build": policy["baseline"]["build"],
            "targets": policy["baseline"]["targets"],
        },
        "audit_run": audit_run,
        "interpretation": [
            "A reference is an instruction-level reference to an imported slot, not an independent API invocation.",
            "A slot may be referenced by more than one instruction.",
            "Symbol names and slot locations do not prove runtime reachability or safe stub semantics.",
            "No symbol is automatically marked safe to weak-link, redirect, or replace with a zero-return stub.",
        ],
        "totals": {
            "reference_count": main["reference_count"] + frameworks["reference_count"],
            "slot_count": main["referenced_slot_count"] + frameworks["referenced_slot_count"],
            "unique_symbol_count": sum(row["unique_symbol_count"] for row in images),
        },
        "images": images,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main-xrefs", required=True, type=Path)
    parser.add_argument("--framework-xrefs", required=True, type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--audit-run", default="")
    parser.add_argument("--commit", default="")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    main_xrefs = json.loads(args.main_xrefs.read_text(encoding="utf-8"))
    framework_xrefs = json.loads(args.framework_xrefs.read_text(encoding="utf-8"))
    policy = json.loads(args.policy.read_text(encoding="utf-8"))
    result = build_inventory(
        main_xrefs, framework_xrefs, policy,
        {"run": args.audit_run, "commit": args.commit},
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    totals = result["totals"]
    print(
        f"Wrote {args.out}: {totals['reference_count']} references, "
        f"{totals['slot_count']} slots, {totals['unique_symbol_count']} unique symbols"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
