#!/usr/bin/env python3
"""Correlate indirect branch sites with missing-framework bind xrefs by function.

This is a proximity inventory only. Sharing a function does not prove an
indirect call invokes the imported API or that the path executes at runtime.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def address(value):
    if value is None:
        return None
    return int(str(value), 16)


def join_xrefs_and_indirect(xrefs: dict, indirect: dict) -> dict:
    refs_by_function = {}
    for hit in xrefs.get("hits", []):
        function_address = (hit.get("function_address") or "").lower()
        if not function_address:
            continue
        refs_by_function.setdefault(function_address, []).append({
            "instruction": hit.get("instruction"),
            "symbol": hit.get("symbol"),
            "library": hit.get("library"),
            "slot_vm_address": hit.get("slot_vm_address"),
        })

    rows = []
    for target in indirect.get("targets", []):
        function_address = (target.get("function_address") or "").lower()
        refs = sorted(
            refs_by_function.get(function_address, []),
            key=lambda item: (address(item["instruction"]) or 0, item["symbol"] or "")
        )
        sites = []
        for site in target.get("sites", []):
            site_address = address(site.get("instruction"))
            nearest = None
            if refs and site_address is not None:
                candidates = [
                    (abs(site_address - address(ref["instruction"])), ref)
                    for ref in refs if address(ref["instruction"]) is not None
                ]
                if candidates:
                    distance, ref = min(candidates, key=lambda item: item[0])
                    nearest = {
                        "instruction": ref["instruction"],
                        "symbol": ref["symbol"],
                        "library": ref["library"],
                        "absolute_distance_bytes": distance,
                    }
            sites.append({
                "instruction": site.get("instruction"),
                "mnemonic": site.get("mnemonic"),
                "register": site.get("register"),
                "classification": site.get("classification"),
                "nearest_bind_xref": nearest,
            })
        rows.append({
            "function_address": function_address or None,
            "bind_xref_count": len(refs),
            "bind_xrefs": refs,
            "indirect_site_count": len(sites),
            "indirect_sites": sites,
            "classification_counts": {
                name: sum(site.get("classification") == name for site in sites)
                for name in sorted({site.get("classification") for site in sites if site.get("classification")})
            },
        })

    rows.sort(key=lambda row: (
        -(row["bind_xref_count"]), -(row["indirect_site_count"]),
        row["function_address"] or ""
    ))
    return {
        "function_count": len(rows),
        "functions_with_bind_xrefs": sum(row["bind_xref_count"] > 0 for row in rows),
        "functions_with_indirect_sites": sum(row["indirect_site_count"] > 0 for row in rows),
        "functions_with_both": sum(
            row["bind_xref_count"] > 0 and row["indirect_site_count"] > 0 for row in rows
        ),
        "total_bind_xrefs": sum(row["bind_xref_count"] for row in rows),
        "total_indirect_sites": sum(row["indirect_site_count"] for row in rows),
        "functions": rows,
        "interpretation": (
            "Function-level and nearest-address correlation only. A shared function or "
            "nearby instruction does not prove the indirect branch calls the imported "
            "symbol, nor does static analysis prove runtime reachability."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xrefs", required=True, type=Path)
    parser.add_argument("--indirect", required=True, type=Path)
    parser.add_argument("--json", required=True, type=Path)
    args = parser.parse_args()
    result = join_xrefs_and_indirect(
        json.loads(args.xrefs.read_text(encoding="utf-8")),
        json.loads(args.indirect.read_text(encoding="utf-8")),
    )
    args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "functions"}, indent=2))
    for row in result["functions"]:
        if row["bind_xref_count"] or row["indirect_site_count"]:
            print(
                f"{row['function_address']}: bind_xrefs={row['bind_xref_count']} "
                f"indirect_sites={row['indirect_site_count']} "
                f"classifications={row['classification_counts']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
