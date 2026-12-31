#!/usr/bin/env python3
"""Compare Mach-O undefined symbols with exports declared by an iOS SDK .tbd tree.

Use an iOS 15.8 SDK directory. A match is evidence of an SDK export; a miss is
only a review candidate because Swift/runtime and re-export details need context.
"""
import argparse, json, re
from pathlib import Path

def symbols_from_tbd(path):
    text=path.read_text(errors="replace")
    found=set()
    in_symbols=False
    for line in text.splitlines():
        if re.match(r"^[A-Za-z_][A-Za-z0-9_-]*\s*:",line):
            in_symbols=line.split(":",1)[0]=="symbols"
            if in_symbols:
                tail=line.split(":",1)[1]
                found.update(re.findall(r"_[A-Za-z0-9_.$]+",tail))
            continue
        if in_symbols:
            if re.match(r"^\S",line):
                in_symbols=False
            else:
                found.update(re.findall(r"^\s*-\s*([A-Za-z_.$][A-Za-z0-9_.$@]*)\s*$",line))
    return found

def undefined_symbols(output):
    result=set()
    for line in output.splitlines():
        parts=line.split()
        if parts:
            token=parts[-1]
            if token.startswith("_") and not token.startswith("__mh_"):
                result.add(token)
    return result

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("audit_json")
    ap.add_argument("--sdk",required=True,help="Path to iPhoneOS15.x.sdk")
    ap.add_argument("--out",required=True)
    args=ap.parse_args()
    sdk=Path(args.sdk)
    tbd_files=list(sdk.rglob("*.tbd"))
    if not tbd_files:
        raise SystemExit("No .tbd export stubs found under SDK path")
    exports=set()
    for p in tbd_files:
        exports.update(symbols_from_tbd(p))
    audit=json.loads(Path(args.audit_json).read_text())
    rows=[]
    for b in audit.get("binaries",[]):
        undef=undefined_symbols(b.get("undefined_symbols",""))
        missing=sorted(undef-exports)
        rows.append({
            "ipa_path":b.get("ipa_path"),
            "undefined_count":len(undef),
            "matched_sdk_exports":len(undef & exports),
            "unmatched_candidates_count":len(missing),
            "unmatched_candidates":missing,
        })
    report={
        "classification":"sdk_export_comparison_candidates",
        "sdk_path":str(sdk),
        "tbd_file_count":len(tbd_files),
        "unique_sdk_export_count":len(exports),
        "binaries":rows,
        "limitations":[
            "Only symbols represented in .tbd stubs are compared; Objective-C selectors, classes, Swift metadata and runtime behavior are not fully covered.",
            "An unmatched symbol is a candidate for manual review, not automatic proof of iOS 15 incompatibility.",
            "Use an actual iOS 15.8 SDK, not the runner's current iOS SDK."
        ]
    }
    Path(args.out).write_text(json.dumps(report,indent=2)+"\n")
    for r in rows:
        print(r["ipa_path"],"undefined",r["undefined_count"],"matched",r["matched_sdk_exports"],"review",r["unmatched_candidates_count"])
    print("SDK exports indexed:",len(exports),"from",len(tbd_files),"stubs")
if __name__=="__main__": main()
