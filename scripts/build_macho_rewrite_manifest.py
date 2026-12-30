#!/usr/bin/env python3
"""Build an Encore-style, slot-exact Mach-O rewrite manifest without patching bytes.

The manifest describes the operations a later, separately reviewed rewriter
would need: add one compatibility LC_LOAD_DYLIB per image and change only the
library ordinal of explicitly approved chained-fixup imports. This tool never
edits a Mach-O or authorizes weak stubs.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


TARGETS = {"ios15", "ios16_2"}
CHAINED_SLOT_SOURCES = {"chained_fixups"}
BLOCKED_KINDS = {"unclassified_swift_symbol", "unclassified_symbol"}


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected JSON object")
    return value


def _dependencies(policy: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result = {}
    for dep in policy.get("dependencies", []):
        provider = dep.get("provider")
        if not provider or provider in result:
            raise ValueError("policy providers must have unique non-empty paths")
        result[provider] = dep
    return result


def _exports(document: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    rows = document.get("exports")
    if not isinstance(rows, list):
        raise ValueError("export manifest must contain an exports array")
    result = {}
    for row in rows:
        key = (row.get("provider", ""), row.get("mangled_name", ""))
        if not all(key) or key in result:
            raise ValueError("exports require unique exact provider/symbol keys")
        result[key] = row
    return result


def build_manifest(inventory: dict[str, Any], policy: dict[str, Any],
                   exports: dict[str, Any], target: str) -> dict[str, Any]:
    if target not in TARGETS:
        raise ValueError(f"unsupported target: {target}")
    if inventory.get("binary_mutated") is not False:
        raise ValueError("input inventory must explicitly be read-only")
    if inventory.get("mode") != "read_only_fixup_slot_inventory":
        raise ValueError("input is not a read-only fixup-slot inventory")
    if inventory.get("target") != target:
        raise ValueError("inventory target does not match requested target")

    deps = _dependencies(policy)
    export_index = _exports(exports)
    operations_by_image: dict[str, list[dict[str, Any]]] = defaultdict(list)
    blocked = []
    symbols = inventory.get("symbols", [])

    for symbol in symbols:
        provider = symbol.get("provider", "")
        name = symbol.get("mangled_name", "")
        kind = symbol.get("symbol_kind", "unknown")
        dep = deps.get(provider)
        disposition = (dep or {}).get("symbol_dispositions", {}).get(name)
        export = export_index.get((provider, name))
        reasons = []

        if not provider or not name:
            reasons.append("missing_exact_import_identity")
        if dep is None:
            reasons.append("provider_not_in_policy")
        if disposition is None:
            reasons.append("no_exact_symbol_policy")
        if kind in BLOCKED_KINDS:
            reasons.append("unclassified_symbol_kind")
        if symbol.get("safe_to_stub") is not False:
            reasons.append("stubbing_must_remain_explicitly_forbidden")
        if disposition is not None:
            if disposition.get(target) != "redirect_to_verified_backport":
                reasons.append("target_policy_does_not_authorize_redirect")
            if disposition.get("abi_review") != "complete":
                reasons.append("abi_review_incomplete")
            if disposition.get("implementation_status") != "implemented_verified":
                reasons.append("backport_not_implemented_and_verified")
            evidence = disposition.get("implementation_evidence")
            if not isinstance(evidence, list) or not evidence:
                reasons.append("implementation_evidence_missing")
        if export is None:
            reasons.append("no_exact_compatibility_export")
        else:
            if export.get("abi_verified") is not True:
                reasons.append("compatibility_export_abi_unverified")
            if export.get("target") not in (None, target):
                reasons.append("compatibility_export_target_mismatch")
            if export.get("exported_name") != name:
                reasons.append("compatibility_export_name_mismatch")
            if not export.get("compatibility_library", "").startswith("/"):
                reasons.append("compatibility_library_must_be_absolute_install_path")

        slots = symbol.get("slots", [])
        if not slots:
            reasons.append("no_fixup_slots")
        by_image: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for slot in slots:
            image = slot.get("image_path")
            if not image:
                reasons.append("slot_missing_image_path")
                continue
            by_image[image].append(slot)

        symbol_ops = []
        for image, image_slots in sorted(by_image.items()):
            import_indexes = {s.get("import_index") for s in image_slots}
            ordinals = {s.get("library_ordinal") for s in image_slots}
            sources = {s.get("slot_source") for s in image_slots}
            kinds = {s.get("slot_kind") for s in image_slots}
            if None in import_indexes:
                reasons.append(f"{image}:missing_import_index")
            if len(import_indexes) != 1:
                reasons.append(f"{image}:inconsistent_import_indexes")
            if None in ordinals or len(ordinals) != 1:
                reasons.append(f"{image}:inconsistent_library_ordinals")
            if not sources or not sources.issubset(CHAINED_SLOT_SOURCES) or kinds != {"bind"}:
                reasons.append(f"{image}:not_exclusively_chained_bind_fixups")
            if any(s.get("file_offset") is None for s in image_slots):
                reasons.append(f"{image}:missing_slot_file_offset")
            weak_values = {bool(s.get("weak_import")) for s in image_slots}
            if len(weak_values) > 1:
                reasons.append(f"{image}:inconsistent_weak_import_flags")
            symbol_ops.append({
                "image_path": image,
                "slice": image_slots[0].get("image_slice"),
                "import_index": next(iter(import_indexes)) if len(import_indexes) == 1 else None,
                "old_library_ordinal": next(iter(ordinals)) if len(ordinals) == 1 else None,
                "new_library_ordinal": "ordinal_of_appended_compatibility_load_command",
                "slots": [{
                    "file_offset": s.get("file_offset"),
                    "vm_address": s.get("vm_address"),
                    "pointer_format": s.get("pointer_format"),
                    "weak_import": bool(s.get("weak_import")),
                    "addend": s.get("addend", 0),
                    "authenticated": bool(s.get("authenticated")),
                    "auth_key": s.get("auth_key"),
                    "auth_diversity": s.get("auth_diversity"),
                    "auth_addr_div": s.get("auth_addr_div"),
                    "pointer_addend": s.get("pointer_addend"),
                } for s in image_slots],
            })

        if reasons:
            blocked.append({
                "provider": provider,
                "mangled_name": name,
                "symbol_kind": kind,
                "slot_count": symbol.get("slot_count", len(slots)),
                "reasons": sorted(set(reasons)),
            })
            continue

        for op in symbol_ops:
            operations_by_image[op["image_path"]].append({
                "provider": provider,
                "mangled_name": name,
                "action": "rewrite_chained_import_library_ordinal",
                "import_index": op["import_index"],
                "old_library_ordinal": op["old_library_ordinal"],
                "new_library_ordinal": op["new_library_ordinal"],
                "slots": op["slots"],
                "compatibility_library": export["compatibility_library"],
                "exported_name": export["exported_name"],
                "implementation_evidence": disposition["implementation_evidence"],
            })

    images = []
    for image_path, ops in sorted(operations_by_image.items()):
        libraries = sorted({op["compatibility_library"] for op in ops})
        if len(libraries) != 1:
            # This version deliberately supports one compatibility dylib per image.
            blocked.append({
                "image_path": image_path,
                "reasons": ["multiple_compatibility_libraries_require_separate_load_command_review"],
            })
            continue
        images.append({
            "image_path": image_path,
            "add_load_command": {
                "command": "LC_LOAD_DYLIB",
                "install_name": libraries[0],
                "ordinal": "append_after_existing_dylib_commands",
            },
            "import_rewrites": sorted(ops, key=lambda x: (x["import_index"], x["mangled_name"])),
        })

    return {
        "schema_version": 1,
        "mode": "encore_style_dry_run_chained_import_manifest",
        "target": target,
        "input_symbol_count": len(symbols),
        "images_with_authorized_operations": len(images),
        "authorized_import_rewrite_count": sum(len(x["import_rewrites"]) for x in images),
        "blocked_symbol_count": len(blocked),
        "images": images,
        "blocked": blocked,
        "safety": {
            "binary_mutated": False,
            "ipa_mutated": False,
            "weak_stubs_authorized": 0,
            "unresolved_symbols_weak_linked": False,
            "runtime_reachability_inferred": False,
            "pac_metadata_preserved_in_plan": True,
            "requires_load_command_capacity_check": True,
            "requires_dylib_ordinal_width_check": True,
            "requires_signature_rebuild": True,
            "requires_backup_and_hash_verification": True,
            "requires_device_runtime_validation": True,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--exports", required=True, type=Path)
    parser.add_argument("--target", required=True, choices=sorted(TARGETS))
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report = build_manifest(read_json(args.inventory), read_json(args.policy),
                            read_json(args.exports), args.target)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
    print(f"Encore-style dry run: {report['authorized_import_rewrite_count']} exact "
          f"import rewrites across {report['images_with_authorized_operations']} images; "
          f"{report['blocked_symbol_count']} blocked; no bytes changed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
