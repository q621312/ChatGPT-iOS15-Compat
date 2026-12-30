#!/usr/bin/env python3
"""Audit Gemini IPA Mach-O dependencies for an iOS 15 compatibility plan.

Read-only: extracts binaries to a temporary directory and records otool/nm output.
It never patches, signs, or modifies the IPA.
"""
from __future__ import annotations
import argparse, json, os, plistlib, subprocess, tempfile, zipfile
from pathlib import Path
from inspect_macho import parse_macho

def run(args):
    p = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return {"returncode": p.returncode, "output": p.stdout}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ipa")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    report = {"source": os.path.basename(args.ipa), "binaries": [], "app_info": {}}
    with zipfile.ZipFile(args.ipa) as z, tempfile.TemporaryDirectory(prefix="gemini-audit-") as td:
        names = z.namelist()
        info_name = next(n for n in names if n.startswith("Payload/") and n.endswith(".app/Info.plist"))
        info = plistlib.loads(z.read(info_name))
        report["app_info"] = {k: info.get(k) for k in (
            "CFBundleIdentifier", "CFBundleShortVersionString", "CFBundleVersion",
            "MinimumOSVersion", "UIDeviceFamily", "UIApplicationSceneManifest",
            "NSExtension", "UIRequiredDeviceCapabilities")}
        count = 0
        for name in names:
            if name.endswith("/") or name.startswith("__MACOSX/"):
                continue
            try:
                data = z.read(name)
            except Exception:
                continue
            slices = parse_macho(data)
            if not slices:
                continue
            count += 1
            local = Path(td) / f"binary-{count}"
            local.write_bytes(data)
            deps = run(["xcrun", "otool", "-L", str(local)])
            loads = run(["xcrun", "otool", "-l", str(local)])
            undefs = run(["xcrun", "nm", "-u", str(local)])
            report["binaries"].append({
                "ipa_path": name, "size_bytes": len(data), "slices": slices,
                "otool_L": deps["output"], "otool_L_returncode": deps["returncode"],
                "load_commands": loads["output"],
                "undefined_symbols": undefs["output"],
                "nm_returncode": undefs["returncode"],
            })
    Path(args.out).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Gemini iOS 15 dependency audit")
    print("Bundle:", report["app_info"].get("CFBundleIdentifier"))
    print("Version:", report["app_info"].get("CFBundleShortVersionString"))
    print("Info.plist minimum OS:", report["app_info"].get("MinimumOSVersion"))
    print("Mach-O binaries audited:", len(report["binaries"]))
    for b in report["binaries"]:
        targets = sorted({f'{s.get("platform")} {s.get("min_os")}' for s in b["slices"]})
        print(f'- {b["ipa_path"]}: {", ".join(targets)}')
        libs = [line.strip() for line in b["otool_L"].splitlines()[1:] if line.strip()]
        print(f'  linked libraries: {len(libs)}')
        print(f'  undefined symbol lines: {max(0, len(b["undefined_symbols"].splitlines())-1)}')
    print("Detailed report:", args.out)
if __name__ == "__main__":
    main()
