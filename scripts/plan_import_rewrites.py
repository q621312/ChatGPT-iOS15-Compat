#!/usr/bin/env python3
"""Build a fail-closed, non-mutating Mach-O import rewrite plan.

This tool does not parse or modify Mach-O files. It joins audited imports,
explicit per-symbol policy, and an exact compatibility-export manifest. A
candidate is emitted only when every evidence gate is explicitly satisfied.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


TARGETS = {"ios15", "ios16_2"}
BLOCKED_KINDS = {"unclassified_swift_symbol"}


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return value


def dependency_map(policy: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result = {}
    for dep in policy.get("dependencies", []):
        provider = dep.get("provider")
        if not provider or provider in result:
            raise ValueError("policy dependencies require unique provider paths")
        result[provider] = dep
    return result


def build_plan(inventory: dict[str, Any], policy: dict[str, Any],
               exports: dict[str, Any], target: str) -> dict[str, Any]:
    if target not in TARGETS:
        raise ValueError(f"unsupported target: {target}")
    deps = dependency_map(policy)
    export_rows = exports.get("exports", [])
    export_index: dict[tuple[str, str], dict[str, Any]] = {}
    for row in export_rows:
        key = (row.get("provider", ""), row.get("mangled_name", ""))
        if not all(key) or key in export_index:
            raise ValueError("export manifest contains missing or duplicate exact keys")
        export_index[key] = row

    planned, blocked = [], []
    for symbol in inventory.get("symbols", []):
        provider = symbol.get("provider", "")
        mangled = symbol.get("mangled_name", "")
        dep = deps.get(provider)
        disposition = (dep or {}).get("symbol_dispositions", {}).get(mangled)
        reasons = []
        if dep is None:
            reasons.append("provider_not_in_policy")
        if disposition is None:
            reasons.append("no_exact_symbol_disposition")
        if symbol.get("symbol_kind") in BLOCKED_KINDS:
            reasons.append("unclassified_symbol_kind")
        if symbol.get("safe_to_stub") is not False:
            reasons.append("inventory_must_explicitly_forbid_stubbing")
        if disposition is not None:
            if disposition.get(target) != "redirect_to_verified_backport":
                reasons.append("target_policy_does_not_authorize_redirect")
            if disposition.get("abi_review") != "complete":
                reasons.append("symbol_abi_review_incomplete")
            if disposition.get("implementation_status") != "implemented_verified":
                reasons.append("backport_implementation_not_verified")
            evidence = disposition.get("implementation_evidence")
            if not isinstance(evidence, list) or not evidence:
                reasons.append("missing_implementation_evidence")
        export = export_index.get((provider, mangled))
        if export is None:
            reasons.append("no_exact_provider_and_symbol_export")
        else:
            if export.get("abi_verified") is not True:
                reasons.append("export_abi_not_verified")
            if export.get("target") not in (None, target):
                reasons.append("export_target_mismatch")
            if export.get("exported_name") != mangled:
                reasons.append("exported_name_mismatch")
            if not export.get("compatibility_library"):
                reasons.append("missing_compatibility_library_identity")
        if reasons:
            blocked.append({
                "provider": provider, "mangled_name": mangled,
                "symbol_kind": symbol.get("symbol_kind"),
                "reference_count": symbol.get("reference_count"),
                "slot_count": symbol.get("slot_count"),
                "reasons": sorted(set(reasons)),
            })
        else:
            planned.append({
                "action": "redirect_import_to_verified_export",
                "provider": provider, "mangled_name": mangled,
                "compatibility_library": export["compatibility_library"],
                "exported_name": export["exported_name"],
                "reference_count": symbol.get("reference_count"),
                "slot_count": symbol.get("slot_count"),
                "implementation_evidence": disposition["implementation_evidence"],
            })

    return {
        "schema_version": 1,
        "mode": "dry_run_only_no_macho_mutation",
        "target": target,
        "input_symbol_count": len(inventory.get("symbols", [])),
        "planned_rewrite_count": len(planned),
        "blocked_symbol_count": len(blocked),
        "planned_rewrites": planned,
        "blocked_symbols": blocked,
        "safety_invariants": [
            "No symbol is stubbed or synthesized by this planner.",
            "Only exact provider plus mangled-name matches can be considered.",
            "Metadata and async symbols require explicit symbol-level ABI review.",
            "No Mach-O load command, bind opcode, chained fixup, signature or IPA is modified.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--exports", required=True, type=Path)
    parser.add_argument("--target", required=True, choices=sorted(TARGETS))
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report = build_plan(load_json(args.inventory), load_json(args.policy),
                        load_json(args.exports), args.target)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
    print(f"Dry run: {report['planned_rewrite_count']} planned, "
          f"{report['blocked_symbol_count']} blocked; no Mach-O files changed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
