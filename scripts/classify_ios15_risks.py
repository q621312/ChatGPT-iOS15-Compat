#!/usr/bin/env python3
"""Classify Gemini Mach-O audit findings into actionable iOS 15 risks.

This is a static triage report, not an API-availability verdict. It deliberately
does not infer that lowering LC_BUILD_VERSION or Info.plist makes an app compatible.
"""
import argparse, json, re
from pathlib import Path

RISK_FRAMEWORKS = {
    "AppIntents", "Charts", "CoreTransferable", "QuickLookThumbnailing",
    "PhotosUI", "_PhotosUI_SwiftUI", "_AVKit_SwiftUI", "_StoreKit_SwiftUI",
    "DeclaredAgeRange",
}
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("audit_json")
    ap.add_argument("--out", required=True)
    a=ap.parse_args()
    src=json.loads(Path(a.audit_json).read_text())
    rows=[]
    for b in src.get("binaries",[]):
        path=b.get("ipa_path","")
        deps=[]
        for line in b.get("otool_L","").splitlines()[1:]:
            m=re.search(r"(/System/Library/Frameworks/([^/]+)\.framework/([^\s ]+)|/usr/lib/([^\s ]+))",line)
            if m:
                framework=m.group(2)
                deps.append({"path":m.group(1) or line.strip(),"framework":framework,
                             "kind":"unknown"})
        loads=b.get("load_commands","")
        for d in deps:
            name=d["path"]
            if re.search(r"cmd LC_LOAD_WEAK_DYLIB[\s\S]{0,300}?name "+re.escape(name),loads):
                d["kind"]="weak"
            elif re.search(r"cmd LC_LOAD_DYLIB[\s\S]{0,300}?name "+re.escape(name),loads):
                d["kind"]="strong"
        symbols=[x.strip() for x in b.get("undefined_symbols","").splitlines()[1:] if x.strip()]
        slices=b.get("slices",[])
        rows.append({
            "ipa_path":path,
            "is_extension":".appex/" in path,
            "deployment_targets":sorted({s.get("min_os") for s in slices if s.get("min_os")}),
            "strong_frameworks":sorted({d["framework"] for d in deps if d["kind"]=="strong" and d["framework"]}),
            "weak_frameworks":sorted({d["framework"] for d in deps if d["kind"]=="weak" and d["framework"]}),
            "review_frameworks":sorted({d["framework"] for d in deps if d["framework"] in RISK_FRAMEWORKS}),
            "undefined_symbol_count":len(symbols),
            "undefined_symbols_sample":symbols[:40],
            "dependency_parse":deps,
        })
    report={
        "classification":"static_triage_only",
        "source":src.get("source"),
        "app_info":src.get("app_info",{}),
        "binary_count":len(rows),
        "binaries":rows,
        "blockers_to_resolve":[
            "Verify each strong framework and symbol against the iOS 15.8 SDK/runtime before attempting a standalone patch.",
            "Determine whether newer APIs are guarded and optional, or required during app startup.",
            "Extensions must be audited independently; removing an extension is acceptable only if the host app does not require it.",
            "A standalone TrollStore IPA cannot depend on jailbreak injection, ElleKit, RootHide, or external tweak loading."
        ]
    }
    Path(a.out).write_text(json.dumps(report,indent=2)+"\n")
    print("Static triage:",report["binary_count"],"Mach-O binaries")
    for x in rows:
        print(x["ipa_path"],"targets=",x["deployment_targets"],
              "strong=",len(x["strong_frameworks"]),
              "weak=",len(x["weak_frameworks"]),
              "review=",",".join(x["review_frameworks"]),
              "undefined=",x["undefined_symbol_count"])
    print("This report does not certify iOS 15 compatibility.")
if __name__=="__main__": main()
