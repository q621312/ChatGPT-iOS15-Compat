#!/usr/bin/env python3
"""Resolve and trace Encore-Lite's own initializer functions in a patched IPA.

Read-only static analysis. It reports resolved initializer slots, function
summaries, and call-site evidence for EncoreApps16 and EncoreUIKit16. It does
not prove that dyld loads the libraries or executes their constructors.
"""
from __future__ import annotations

import argparse
import json
import tempfile
import zipfile
from pathlib import Path

try:
    from .audit_initializer_targets import audit_image as resolve_initializers
    from .audit_initializer_code import audit_image as disassemble_initializers
    from .audit_initializer_call_edges import trace_image
except ImportError:  # direct script execution from the scripts directory
    from audit_initializer_targets import audit_image as resolve_initializers
    from audit_initializer_code import audit_image as disassemble_initializers
    from audit_initializer_call_edges import trace_image

TARGETS = {
    "EncoreApps16": "Payload/ChatGPT.app/Frameworks/e/EncoreApps16.dylib",
    "EncoreUIKit16": "Payload/ChatGPT.app/Frameworks/e/EncoreUIKit16.dylib",
}


def summarize(label: str, init_report: dict, code_rows: list[dict], call_report: dict) -> dict:
    resolved = [row for row in init_report["initializers"] if row.get("status") == "resolved-text"]
    return {
        "image": label,
        "path": TARGETS[label],
        "initializer_count": init_report["initializer_count"],
        "initializer_status_counts": init_report["status_counts"],
        "resolved_text_initializer_count": len(resolved),
        "disassembled_initializer_count": sum(row.get("instruction_count", 0) > 0 for row in code_rows),
        "disassembly_rows": code_rows,
        "call_edge_trace": call_report,
        "scope": "Static constructor-slot and call-site evidence only; no proof of dlopen success or runtime execution.",
    }


def audit(ipa: Path, objdump: str) -> dict:
    results = []
    with tempfile.TemporaryDirectory(prefix="encore-init-audit-") as temp:
        with zipfile.ZipFile(ipa) as archive:
            members = set(archive.namelist())
            for label, member in TARGETS.items():
                if member not in members:
                    raise ValueError(f"required Encore image missing: {member}")
                image = Path(temp) / f"{label}.dylib"
                image.write_bytes(archive.read(member))
                init_report = resolve_initializers(label, image)
                targets = [
                    row["target"] for row in init_report["initializers"]
                    if row.get("status") == "resolved-text" and row.get("target")
                ]
                code_rows = disassemble_initializers(label, image, targets, objdump)
                call_report = trace_image(label, image, objdump)
                results.append(summarize(label, init_report, code_rows, call_report))
    return {
        "scope": "EncoreApps16/EncoreUIKit16 static initializer resolution and call-site trace; not runtime loading or execution proof.",
        "images": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ipa", required=True, type=Path)
    parser.add_argument("--objdump", default="/usr/bin/llvm-objdump")
    parser.add_argument("--json", required=True, type=Path)
    args = parser.parse_args()
    report = audit(args.ipa, args.objdump)
    for image in report["images"]:
        calls = image["call_edge_trace"].get("traces", [])
        direct = sum(row.get("direct_bl_count", 0) for row in calls)
        indirect = sum(row.get("indirect_blr_count", 0) for row in calls)
        print(
            f'[{image["image"]}] init={image["initializer_count"]} '
            f'resolved_text={image["resolved_text_initializer_count"]} '
            f'disassembled={image["disassembled_initializer_count"]} '
            f'direct_BL={direct} indirect_BLR={indirect}'
        )
    args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
