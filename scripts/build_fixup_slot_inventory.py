#!/usr/bin/env python3
"""Join real IPA dyld fixup slots to the evidence-gated compatibility policy.

This is descriptive inventory only. It never edits a Mach-O, infers runtime
reachability, or authorizes an import redirect or stub.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


TARGETS = {"ios15", "ios16_2"}
SLOT_FIELDS = (
    "slot_source", "slot_kind", "stream_kind", "file_offset", "vm_address",
    "segment", "segment_index", "segment_offset", "library_ordinal",
    "weak_import", "addend", "pointer_format", "import_index",
    "pointer_addend", "authenticated", "auth_diversity", "auth_addr_div",
    "auth_key", "target_value", "target_kind",
)


def build_inventory(audit: dict[str, Any], policy: dict[str, Any],
                    target: str) -> dict[str, Any]:
    if target not in TARGETS:
        raise ValueError(f"unsupported target: {target}")
    if audit.get("binary_mutated") is not False:
        raise ValueError("audit must explicitly confirm the IPA was not mutated")
    if audit.get("errors"):
        raise ValueError("audit contains Mach-O parse errors; refusing incomplete join")
    if audit.get("unsupported_images"):
        raise ValueError("audit contains unsupported images; refusing incomplete join")

    dependencies = {}
    for dep in policy.get("dependencies", []):
        provider = dep.get("provider")
        if not provider or provider in dependencies:
            raise ValueError("policy dependencies require unique provider paths")
        dependencies[provider] = dep

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    seen_slots = set()
    matched_slot_count = 0
    for image in audit.get("images", []):
        image_path = image.get("path")
        image_slice = image.get("slice")
        for slot in image.get("fixup_slots", []):
            provider, symbol = slot.get("library"), slot.get("symbol")
            if provider not in dependencies or not symbol:
                continue
            file_offset = slot.get("file_offset")
            identity = (image_path, image_slice, file_offset)
            if file_offset is not None:
                if identity in seen_slots:
                    raise ValueError(f"duplicate fixup slot identity: {identity}")
                seen_slots.add(identity)
            row = {key: slot[key] for key in SLOT_FIELDS if key in slot}
            row["image_path"] = image_path
            row["image_slice"] = image_slice
            grouped[(provider, symbol)].append(row)
            matched_slot_count += 1

    symbols = []
    for (provider, mangled_name), slots in sorted(grouped.items()):
        dep = dependencies[provider]
        disposition = dep.get("symbol_dispositions", {}).get(mangled_name)
        if disposition:
            symbol_kind = disposition.get("kind", "unclassified_symbol")
        elif mangled_name.startswith(("_$s", "$s")):
            symbol_kind = "unclassified_swift_symbol"
        else:
            symbol_kind = "unclassified_symbol"
        weak_count = sum(bool(slot.get("weak_import")) for slot in slots)
        addends = sorted({slot.get("addend", 0) for slot in slots})
        pointer_formats = sorted({
            slot["pointer_format"] for slot in slots
            if slot.get("pointer_format") is not None
        })
        symbols.append({
            "provider": provider,
            "mangled_name": mangled_name,
            "symbol_kind": symbol_kind,
            "reference_count": None,
            "slot_count": len(slots),
            "weak_import_count": weak_count,
            "strong_import_count": len(slots) - weak_count,
            "addends": addends,
            "pointer_formats": pointer_formats,
            "safe_to_stub": False,
            "symbol_policy": disposition,
            "dependency_disposition": dep.get("disposition", {}).get(target),
            "implementation_status": (
                disposition.get("implementation_status") if disposition
                else dep.get("implementation_status", "not_started")
            ),
            "slots": slots,
        })

    audit_summary = audit.get("summary", {})
    return {
        "schema_version": 1,
        "mode": "read_only_fixup_slot_inventory",
        "target": target,
        "baseline": policy.get("baseline", {}),
        "audit": {
            "ipa_sha256": audit_summary.get("ipa_sha256"),
            "macho_images_parsed": audit_summary.get("macho_images_parsed"),
            "all_fixup_slots": audit_summary.get("all_fixup_slots"),
            "classic_bind_stream_errors": audit_summary.get("classic_bind_stream_errors"),
        },
        "summary": {
            "policy_provider_count": len(dependencies),
            "matched_symbol_count": len(symbols),
            "matched_fixup_slot_count": matched_slot_count,
            "symbols_with_exact_policy": sum(
                row["symbol_policy"] is not None for row in symbols
            ),
            "symbols_without_exact_policy": sum(
                row["symbol_policy"] is None for row in symbols
            ),
            "weak_import_slot_count": sum(row["weak_import_count"] for row in symbols),
            "redirect_candidates": 0,
            "stubs_authorized": 0,
        },
        "safety_invariants": [
            "Slots are matched by exact provider path and exact mangled symbol.",
            "A fixup slot is not an instruction reference or proof of runtime reachability.",
            "Weak-import status, addends, pointer format and PAC metadata are retained.",
            "No symbol is authorized for redirection or stubbing by this inventory.",
            "No Mach-O bytes, signature, or IPA contents are modified.",
        ],
        "symbols": symbols,
        "binary_mutated": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", required=True, type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--target", required=True, choices=sorted(TARGETS))
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    audit = json.loads(args.audit.read_text(encoding="utf-8"))
    policy = json.loads(args.policy.read_text(encoding="utf-8"))
    result = build_inventory(audit, policy, args.target)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\\n",
                        encoding="utf-8")
    print(
        f"Matched {result['summary']['matched_symbol_count']} symbols and "
        f"{result['summary']['matched_fixup_slot_count']} slots; "
        "0 redirects, 0 stubs, read-only"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
