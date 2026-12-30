#!/usr/bin/env python3
"""Demangle imported Swift symbols and classify ABI-sensitive symbol kinds.

This is an inventory tool, not a compatibility decision engine. It deliberately
never marks a symbol safe to stub, weak-link, or redirect.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Sequence


def validate_xrefs(document: dict[str, Any], label: str) -> None:
    if not isinstance(document.get("hits"), list):
        raise ValueError(f"{label}: hits must be a list")
    if len(document["hits"]) != document.get("reference_count"):
        raise ValueError(f"{label}: reference_count mismatch")
    slots = {hit["slot_vm_address"] for hit in document["hits"]}
    if len(slots) != document.get("referenced_slot_count"):
        raise ValueError(f"{label}: referenced_slot_count mismatch")
    for hit in document["hits"]:
        for field in ("library", "symbol", "slot_vm_address", "instruction",
                      "function_address", "segment"):
            if field not in hit:
                raise ValueError(f"{label}: hit missing {field}")


def classify_demangled_name(name: str) -> str:
    """Classify demangled Swift symbols without making compatibility decisions."""
    if name.startswith("async function pointer"):
        return "swift_async_entrypoint"
    if name.startswith("protocol conformance descriptor") or name.startswith("protocol witness table"):
        return "swift_conformance_metadata"
    if name.startswith("protocol descriptor"):
        return "swift_protocol_descriptor"
    if name.startswith("nominal type descriptor"):
        return "swift_nominal_type_descriptor"
    if name.startswith("type metadata accessor") or name.startswith("opaque type descriptor"):
        return "swift_type_metadata"
    if name.startswith("enum case for") or name.startswith("static "):
        return "swift_enum_or_static_value"
    if ".init(" in name or name.endswith(".init()"):
        return "swift_initializer"
    if name.startswith(("Observation.", "Observation ")):
        return "swift_function_or_method"
    return "unclassified_swift_symbol"


def target_framework_state(provider: str) -> dict[str, str]:
    if "AppIntents.framework" in provider or "ActivityKit.framework" in provider:
        return {
            "ios15": "framework_absent",
            "ios16_2": "framework_present_symbol_availability_unverified",
        }
    if "FinanceKit.framework" in provider or "MarketplaceKit.framework" in provider:
        return {"ios15": "framework_absent", "ios16_2": "framework_absent"}
    if "libswiftObservation" in provider:
        return {"ios15": "runtime_library_absent", "ios16_2": "runtime_library_absent"}
    return {"ios15": "provider_availability_unclassified",
            "ios16_2": "provider_availability_unclassified"}


def build_report(main: dict[str, Any], frameworks: dict[str, Any],
                 demangled_by_symbol: dict[str, str],
                 audit_run: dict[str, str] | None = None) -> dict[str, Any]:
    validate_xrefs(main, "main-xrefs")
    validate_xrefs(frameworks, "framework-xrefs")
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for document in (main, frameworks):
        for hit in document["hits"]:
            grouped[(hit["library"], hit["symbol"])].append(hit)

    symbols = []
    for (provider, mangled), hits in sorted(grouped.items()):
        demangled = demangled_by_symbol.get(mangled)
        if demangled is None:
            raise ValueError(f"missing demangled result for {mangled}")
        symbols.append({
            "provider": provider,
            "mangled_name": mangled,
            "demangled_name": demangled,
            "symbol_kind": classify_demangled_name(demangled),
            "reference_count": len(hits),
            "slot_count": len({h["slot_vm_address"] for h in hits}),
            "slot_vm_addresses": sorted({h["slot_vm_address"] for h in hits}),
            "instruction_addresses": sorted({h["instruction"] for h in hits}),
            "function_addresses": sorted({h["function_address"] for h in hits}),
            "abi_review": "required",
            "target_framework_state": target_framework_state(provider),
            "compatibility_disposition": "unresolved_blocker",
            "safe_to_stub": False,
        })

    provider_counts = {}
    for provider in sorted({row["provider"] for row in symbols}):
        rows = [row for row in symbols if row["provider"] == provider]
        provider_counts[provider] = {
            "unique_symbols": len(rows),
            "references": sum(row["reference_count"] for row in rows),
            "slots": sum(row["slot_count"] for row in rows),
            "kinds": dict(sorted(Counter(row["symbol_kind"] for row in rows).items())),
        }

    return {
        "schema_version": 1,
        "audit_run": audit_run or {},
        "totals": {
            "unique_symbols": len(symbols),
            "references": sum(row["reference_count"] for row in symbols),
            "slots": sum(row["slot_count"] for row in symbols),
        },
        "provider_counts": provider_counts,
        "interpretation": [
            "Swift demangling identifies symbol-level type and ABI families; it does not establish runtime reachability.",
            "Async entrypoints, metadata, protocol conformances, enum cases and static getters require different compatibility strategies.",
            "Every symbol remains unresolved and unsafe to stub until ABI and call/data-use review is complete.",
        ],
        "symbols": symbols,
    }


def demangle_symbols(symbols: Sequence[str], executable: str = "swift-demangle") -> dict[str, str]:
    result = subprocess.run(
        [executable], input="\n".join(symbols) + "\n",
        text=True, capture_output=True, check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"{executable} failed")
    lines = result.stdout.splitlines()
    if len(lines) != len(symbols):
        raise RuntimeError(
            f"demangler returned {len(lines)} lines for {len(symbols)} symbols"
        )
    return dict(zip(symbols, lines))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main-xrefs", required=True, type=Path)
    parser.add_argument("--framework-xrefs", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--demangler", default="swift-demangle")
    parser.add_argument("--audit-run", default="")
    args = parser.parse_args()

    main_xrefs = json.loads(args.main_xrefs.read_text(encoding="utf-8"))
    framework_xrefs = json.loads(args.framework_xrefs.read_text(encoding="utf-8"))
    validate_xrefs(main_xrefs, "main-xrefs")
    validate_xrefs(framework_xrefs, "framework-xrefs")
    symbols = sorted({
        hit["symbol"]
        for document in (main_xrefs, framework_xrefs)
        for hit in document["hits"]
    })
    demangled = demangle_symbols(symbols, args.demangler)
    report = build_report(
        main_xrefs, framework_xrefs, demangled,
        {"run": args.audit_run},
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
    print(
        f"Wrote {args.out}: {report['totals']['unique_symbols']} symbols, "
        f"{report['totals']['references']} refs, {report['totals']['slots']} slots"
    )
    for provider, counts in report["provider_counts"].items():
        print(f"- {provider}: {counts['unique_symbols']} symbols; {counts['kinds']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
