#!/usr/bin/env python3
"""Compare Mach-O undefined symbols with exports declared by an iOS SDK .tbd tree.

Supports legacy top-level symbols lists and modern TAPI v3/v4 exports entries.
A match is evidence of an SDK export; a miss is only a review candidate.
"""
import argparse
import json
import re
from pathlib import Path

SYMBOL_RE = re.compile(r"(?<![A-Za-z0-9])(_[A-Za-z0-9_.$?@-]+)")

def symbols_from_tbd(path):
    """Extract symbols from legacy and TAPI v3/v4 .tbd YAML layouts."""
    lines = path.read_text(errors="replace").splitlines()
    found = set()
    i = 0
    while i < len(lines):
        line = lines[i]
        # TAPI v3/v4 nests symbols under one or more exports: records.
        match = re.match(r"^(\s*)symbols\s*:\s*(.*)$", line)
        if not match:
            i += 1
            continue
        indent = len(match.group(1))
        value = match.group(2).strip()
        if value:
            found.update(SYMBOL_RE.findall(value))
            i += 1
            continue
        # YAML block sequence: collect only child lines belonging to this key.
        i += 1
        while i < len(lines):
            candidate = lines[i]
            if not candidate.strip() or candidate.lstrip().startswith("#"):
                i += 1
                continue
            current_indent = len(candidate) - len(candidate.lstrip())
            if current_indent <= indent:
                break
            # A sibling property (e.g. objc-classes) ends this symbols list.
            if current_indent == indent + 2 and re.match(r"\s*[A-Za-z_][A-Za-z0-9_-]*\s*:", candidate):
                break
            found.update(SYMBOL_RE.findall(candidate))
            i += 1
    return found

def undefined_symbols(output):
    result = set()
    for line in output.splitlines():
        parts = line.split()
        if parts:
            token = parts[-1]
            if token.startswith("_") and not token.startswith("__mh_"):
                result.add(token)
    return result

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audit_json")
    ap.add_argument("--sdk", required=True, help="Path to iPhoneOS15.x.sdk")
    ap.add_argument("--out", required=True)
    ap.add_argument("--sdk-provenance", default="unspecified")
    args = ap.parse_args()
    sdk = Path(args.sdk)
    tbd_files = list(sdk.rglob("*.tbd"))
    if not tbd_files:
        raise SystemExit("No .tbd export stubs found under SDK path")
    exports = set()
    for p in tbd_files:
        exports.update(symbols_from_tbd(p))
    audit = json.loads(Path(args.audit_json).read_text())
    rows = []
    for binary in audit.get("binaries", []):
        undef = undefined_symbols(binary.get("undefined_symbols", ""))
        missing = sorted(undef - exports)
        rows.append({
            "ipa_path": binary.get("ipa_path"),
            "undefined_count": len(undef),
            "matched_sdk_exports": len(undef & exports),
            "unmatched_candidates_count": len(missing),
            "unmatched_candidates": missing,
        })
    report = {
        "classification": "sdk_export_comparison_candidates",
        "sdk_path": str(sdk),
        "sdk_provenance": args.sdk_provenance,
        "tbd_file_count": len(tbd_files),
        "unique_sdk_export_count": len(exports),
        "binaries": rows,
        "limitations": [
            "Only symbols represented in .tbd stubs are compared; Objective-C selectors, classes, Swift metadata and runtime behavior are not fully covered.",
            "An unmatched symbol is a candidate for manual review, not automatic proof of iOS 15 incompatibility.",
            "Patched SDK distributions may include private exports; a match proves only that a symbol is represented in that SDK export set, not that it is a public API or imported from the correct dylib.",
            "Pinned iOS 15.6 SDK coverage does not include APIs first introduced in iOS 15.7 or 15.8; those need separate checks."
        ]
    }
    Path(args.out).write_text(json.dumps(report, indent=2) + "\\n")
    for row in rows:
        print(row["ipa_path"], "undefined", row["undefined_count"],
              "matched", row["matched_sdk_exports"],
              "review", row["unmatched_candidates_count"])
    print("SDK exports indexed:", len(exports), "from", len(tbd_files), "stubs")

if __name__ == "__main__":
    main()
