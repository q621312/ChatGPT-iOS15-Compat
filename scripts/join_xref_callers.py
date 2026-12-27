#!/usr/bin/env python3
"""Join missing-library bind xrefs with direct callers of their containing functions.

The join is address-based. Imported symbols are evidence that a function references
an API surface; direct callers are static BL edges, not proof of runtime reachability.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def join_xrefs_and_callers(xrefs: dict, callers: dict) -> dict:
    caller_rows = {
        row["target"].lower(): row
        for row in callers.get("targets", [])
        if row.get("target")
    }
    joined = []
    unmatched = []
    for row in xrefs.get("references_by_function", []):
        address = (row.get("function_address") or "").lower()
        caller = caller_rows.get(address)
        entry = {
            "function_address": address or None,
            "function": row.get("function"),
            "library": row.get("library"),
            "reference_count": row.get("reference_count", 0),
            "symbols": sorted(set(row.get("symbols", []))),
            "caller_count": caller.get("caller_count", 0) if caller else 0,
            "callers": caller.get("callers", []) if caller else [],
            "caller_record_found": caller is not None,
        }
        joined.append(entry)
        if caller is None:
            unmatched.append(address or "<missing-address>")
    joined.sort(key=lambda item: (
        item["library"] or "", -(item["caller_count"]),
        -(item["reference_count"]), item["function_address"] or ""
    ))
    return {
        "xref_function_count": len(joined),
        "matched_caller_record_count": len(joined) - len(unmatched),
        "unmatched_caller_record_count": len(unmatched),
        "functions_with_direct_callers": sum(row["caller_count"] > 0 for row in joined),
        "total_direct_caller_edges": sum(row["caller_count"] for row in joined),
        "functions": joined,
        "unmatched_function_addresses": unmatched,
        "interpretation": (
            "Static correlation only: imported symbols occur in the containing "
            "function; BL callers do not establish runtime reachability or launch criticality."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xrefs", required=True, type=Path)
    parser.add_argument("--callers", required=True, type=Path)
    parser.add_argument("--json", required=True, type=Path)
    args = parser.parse_args()
    xrefs = json.loads(args.xrefs.read_text(encoding="utf-8"))
    callers = json.loads(args.callers.read_text(encoding="utf-8"))
    result = join_xrefs_and_callers(xrefs, callers)
    args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "functions"}, indent=2))
    print("Per-function API/caller correlation:")
    for row in result["functions"]:
        print(
            f"  {row['library'] or '<unknown>'}: {row['function_address']} "
            f"refs={row['reference_count']} callers={row['caller_count']} "
            f"symbols={','.join(row['symbols'])}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
