#!/usr/bin/env python3
"""Classify Gemini Mach-O dependencies into iOS 15 launch and feature risks.

Static triage only: this does not prove runtime/API compatibility and never patches binaries.
"""
import argparse, json, re
from pathlib import Path

# Frameworks introduced after iOS 15. Strong loads are potential dyld launch blockers.
POST_IOS15 = {
    "AppIntents": "iOS 16",
    "Charts": "iOS 16",
    "CoreTransferable": "iOS 16",
    "DeclaredAgeRange": "iOS 17",
}
REVIEW_FRAMEWORKS = {
    "_PhotosUI_SwiftUI", "_AVKit_SwiftUI", "_StoreKit_SwiftUI",
    "QuickLookThumbnailing", "PhotosUI", "UniformTypeIdentifiers",
}

def load_kinds(load_commands):
    kinds = {}
    # otool -l formats each load command as a block ending at the next 'Load command'.
    blocks = re.split(r"(?=Load command \d+)", load_commands)
    for block in blocks:
        m = re.search(r"cmd (LC_LOAD_WEAK_DYLIB|LC_LOAD_DYLIB|LC_REEXPORT_DYLIB|LC_LOAD_UPWARD_DYLIB|LC_LAZY_LOAD_DYLIB)", block)
        n = re.search(r"name (.+?) \(offset \d+\)", block)
        if m and n:
            kinds[n.group(1)] = {
                "LC_LOAD_WEAK_DYLIB": "weak",
                "LC_LOAD_DYLIB": "strong",
                "LC_REEXPORT_DYLIB": "reexport",
                "LC_LOAD_UPWARD_DYLIB": "upward",
                "LC_LAZY_LOAD_DYLIB": "lazy",
            }[m.group(1)]
    return kinds

def framework_name(path):
    m = re.search(r"/([^/]+)\.framework/", path)
    return m.group(1) if m else None

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("audit_json")
    ap.add_argument("--out", required=True)
    a=ap.parse_args()
    src=json.loads(Path(a.audit_json).read_text())
    rows=[]
    for b in src.get("binaries",[]):
        path=b.get("ipa_path","")
        kinds=load_kinds(b.get("load_commands",""))
        deps=[]
        for line in b.get("otool_L","").splitlines()[1:]:
            dep=line.strip().split(" (compatibility version",1)[0]
            if not dep:
                continue
            fw=framework_name(dep)
            deps.append({"path":dep,"framework":fw,"kind":kinds.get(dep,"unknown")})
        symbols=[x.strip() for x in b.get("undefined_symbols","").splitlines()[1:] if x.strip()]
        slices=b.get("slices",[])
        blockers=[]
        for d in deps:
            fw=d["framework"]
            if fw in POST_IOS15 and d["kind"] in ("strong","reexport","upward"):
                blockers.append({"framework":fw,"introduced":POST_IOS15[fw],"link_kind":d["kind"],"path":d["path"]})
        rows.append({
            "ipa_path":path,
            "is_extension":".appex/" in path,
            "deployment_targets":sorted({s.get("min_os") for s in slices if s.get("min_os")}),
            "strong_frameworks":sorted({d["framework"] for d in deps if d["kind"]=="strong" and d["framework"]}),
            "weak_frameworks":sorted({d["framework"] for d in deps if d["kind"]=="weak" and d["framework"]}),
            "post_ios15_strong_link_blockers":blockers,
            "feature_review_frameworks":sorted({d["framework"] for d in deps if d["framework"] in REVIEW_FRAMEWORKS}),
            "undefined_symbol_count":len(symbols),
            "undefined_symbols_sample":symbols[:60],
            "dependency_parse":deps,
        })
    report={
        "classification":"static_triage_only",
        "source":src.get("source"),
        "app_info":src.get("app_info",{}),
        "binary_count":len(rows),
        "binaries":rows,
        "blockers_to_resolve":[
            "Any strong link to an iOS 16+ framework must be removed, weak-linked with all runtime access guarded, or replaced before iOS 15 launch can be considered.",
            "Undefined symbols must be compared against iOS 15 exports; this report only inventories them.",
            "Modern APIs may be referenced dynamically or through Swift metadata even when framework loading is fixed.",
            "Extensions are separate executables and need independent compatibility decisions.",
            "The final IPA must run without jailbreak injection, ElleKit, RootHide, or external tweak loading."
        ]
    }
    Path(a.out).write_text(json.dumps(report,indent=2)+"\n")
    print("Static triage:",len(rows),"Mach-O binaries")
    for x in rows:
        print(x["ipa_path"],"strong-link blockers=",[(z["framework"],z["introduced"]) for z in x["post_ios15_strong_link_blockers"]])
    print("This report does not certify iOS 15 compatibility.")
if __name__=="__main__": main()
