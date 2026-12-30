#!/usr/bin/env python3
"""Validate the compatibility disposition manifest before any Mach-O rewrite.

This is an original policy gate, not a binary patcher. It deliberately refuses
unsafe blanket weak-linking and zero-return stubs until binary evidence proves
that a symbol is an ordinary call-only import behind a feature guard.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POLICY = ROOT / "compat" / "compatibility-policy.json"


class PolicyError(ValueError):
    pass


def validate_policy(policy: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if policy.get("schema_version") != 1:
        errors.append("schema_version must be 1")

    baseline = policy.get("baseline", {})
    if baseline.get("bundle_id") != "com.openai.chat":
        errors.append("baseline bundle_id does not match the analyzed ChatGPT app")
    if baseline.get("version") != "1.2026.342":
        errors.append("baseline version does not match the pinned IPA")
    if baseline.get("targets") != ["ios15", "ios16_2"]:
        errors.append("targets must be exactly ios15 and ios16_2")

    invariants = policy.get("rewrite_invariants", {})
    required_true = (
        "require_decrypted_macho",
        "require_thin_arm64",
        "require_supported_fixup_format",
        "verify_actual_compat_exports_before_redirect",
        "preserve_weak_import_flag_unless_abi_reviewed",
        "never_zero_stub_metadata_or_witness_symbols",
        "never_zero_stub_feature_frameworks_without_proven_feature_gate",
        "keep_original_bundle_and_rollback_manifest",
        "no_minimum_os_only_patch",
    )
    for key in required_true:
        if invariants.get(key) is not True:
            errors.append(f"rewrite invariant must remain enabled: {key}")

    dependencies = policy.get("dependencies")
    if not isinstance(dependencies, list) or not dependencies:
        return errors + ["dependencies must be a non-empty list"]

    seen: set[str] = set()
    for dep in dependencies:
        name = dep.get("name", "<unnamed>")
        if name in seen:
            errors.append(f"duplicate dependency: {name}")
        seen.add(name)

        for key in ("provider", "evidence", "availability", "disposition",
                    "implementation_status", "safe_action", "forbidden_shortcuts"):
            if key not in dep:
                errors.append(f"{name}: missing required field {key}")

        availability = dep.get("availability", {})
        disposition = dep.get("disposition", {})
        for target in ("ios15", "ios16_2"):
            if target not in availability or target not in disposition:
                errors.append(f"{name}: missing {target} availability/disposition")
            if availability.get(target) == "absent" and disposition.get(target) == "native":
                errors.append(f"{name}: absent provider cannot be marked native on {target}")

        symbol_dispositions = dep.get("symbol_dispositions", {})
        imported_symbols = dep.get("evidence", {}).get("imported_symbols", [])
        if not isinstance(symbol_dispositions, dict):
            errors.append(f"{name}: symbol_dispositions must be an object")
            symbol_dispositions = {}
        if len(imported_symbols) != len(set(imported_symbols)):
            errors.append(f"{name}: imported_symbols contains duplicates")
        for symbol in imported_symbols:
            record = symbol_dispositions.get(symbol)
            if not isinstance(record, dict):
                errors.append(f"{name}: imported symbol lacks exact disposition: {symbol}")
                continue
            for target in ("ios15", "ios16_2"):
                if target not in record:
                    errors.append(f"{name}: {symbol} lacks {target} symbol disposition")
            if record.get("implementation_status") == "implemented" and not record.get("implementation_evidence"):
                errors.append(f"{name}: {symbol} marked implemented without implementation_evidence")
            if record.get("abi_review") != "complete" and record.get("implementation_status") == "implemented":
                errors.append(f"{name}: {symbol} cannot be implemented before ABI review is complete")

        action = dep.get("action")
        if action == "zero_return_stub":
            proof = dep.get("proof", {})
            required_proof = (
                "core_framework",
                "ordinary_function",
                "call_only_import",
                "slot_never_read_as_data",
                "not_metadata_or_witness",
                "feature_gate_proven",
            )
            for key in required_proof:
                if proof.get(key) is not True:
                    errors.append(f"{name}: zero-return stub lacks proof: {key}")

        if action == "inert_feature_module":
            proof = dep.get("proof", {})
            if proof.get("feature_gate_proven") is not True:
                errors.append(f"{name}: inert module requires a proven feature gate")
            if proof.get("lossy_feature_behavior_declared") is not True:
                errors.append(f"{name}: inert module must declare the feature as unavailable")

        if dep.get("implementation_status") == "implemented" and not dep.get("implementation_evidence"):
            errors.append(f"{name}: implemented status requires implementation_evidence")

    required = {"AppIntents", "ActivityKit", "FinanceKit", "MarketplaceKit", "libswiftObservation"}
    missing = required - seen
    if missing:
        errors.append("missing required dependency records: " + ", ".join(sorted(missing)))

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    args = parser.parse_args()
    try:
        policy = json.loads(args.policy.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    errors = validate_policy(policy)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1

    print(f"Compatibility policy valid: {len(policy['dependencies'])} dependency records")
    for dep in policy["dependencies"]:
        a = dep["availability"]
        d = dep["disposition"]
        print(f"- {dep['name']}: iOS 15={a['ios15']} -> {d['ios15']}; "
              f"iOS 16.2={a['ios16_2']} -> {d['ios16_2']} "
              f"[{dep['implementation_status']}]")
    print("No Mach-O rewriting or IPA build was performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
