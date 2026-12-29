#!/usr/bin/env python3
"""Trace direct and indirect call instructions in resolved Mach-O initializers.

This is a static call-site inventory only. Direct BL targets may be linker
stubs; BLR targets are runtime-indirect. Neither category proves execution.
"""
from __future__ import annotations

import argparse
import bisect
import json
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

try:
    from .audit_initializer_targets import TARGETS, audit_image
    from .disassemble_macho_functions import parse_macho, function_starts, make_slice, run
except ImportError:
    from audit_initializer_targets import TARGETS, audit_image
    from disassemble_macho_functions import parse_macho, function_starts, make_slice, run

CALL_RE = re.compile(r"^\s*([0-9a-fA-F]+):.*?\b(bl|blr)\s+(.+?)\s*$")


def parse_call_sites(disassembly: str) -> dict:
    direct, indirect = [], []
    for line in disassembly.splitlines():
        match = CALL_RE.match(line)
        if not match:
            continue
        address, opcode, operand = match.groups()
        site = {"instruction": hex(int(address, 16)), "operand": operand.strip()}
        if opcode == "bl":
            target = re.match(r"(?:0x)?([0-9a-fA-F]+)\b", operand.strip())
            if target:
                site["target"] = hex(int(target.group(1), 16))
            direct.append(site)
        else:
            indirect.append(site)
    return {"direct_bl_count": len(direct), "direct_bl": direct,
            "indirect_blr_count": len(indirect), "indirect_blr": indirect}


def summarize_image_traces(image_report: dict) -> dict:
    """Return deterministic coverage and call-site totals for one image."""
    traces = image_report.get("traces", [])
    completed = [row for row in traces if row.get("status") == "disassembled"]
    return {
        "initializer_count": image_report.get("initializer_count", len(traces)),
        "disassembled_initializer_count": len(completed),
        "unresolved_initializer_count": len(traces) - len(completed),
        "direct_bl_count": sum(row.get("direct_bl_count", 0) for row in completed),
        "indirect_blr_count": sum(row.get("indirect_blr_count", 0) for row in completed),
    }


def summarize_report(images: list[dict]) -> dict:
    """Aggregate per-image summaries without losing the detailed traces."""
    summaries = {row["image"]: summarize_image_traces(row) for row in images}
    totals = {
        key: sum(item[key] for item in summaries.values())
        for key in ("initializer_count", "disassembled_initializer_count",
                    "unresolved_initializer_count", "direct_bl_count",
                    "indirect_blr_count")
    }
    return {"summary": {"images": summaries, "totals": totals}}

def trace_image(label: str, image: Path, objdump: str) -> dict:
    init_report = audit_image(label, image)
    raw, segments = parse_macho(image)
    starts = function_starts(objdump, image)
    traces = []
    with tempfile.TemporaryDirectory(prefix="initializer-calls-") as temp:
        for row in init_report["initializers"]:
            if row.get("status") != "resolved-text":
                continue
            target = int(row["target"], 16)
            index = bisect.bisect_right(starts, target) - 1
            if index < 0:
                traces.append({"initializer": row["slot"], "target": row["target"],
                               "status": "no_function_start"})
                continue
            start = starts[index]
            end = starts[index + 1] if index + 1 < len(starts) else start + 4
            if not start <= target < end or end - start > 8192:
                traces.append({"initializer": row["slot"], "target": row["target"],
                               "function": hex(start), "status": "function_boundary_or_size_unresolved"})
                continue
            sliced = Path(temp) / f"{start:x}.macho"
            try:
                make_slice(raw, segments, start, end - start, sliced)
                text = run([objdump, "--macho", "--disassemble", str(sliced)], 30)
                calls = parse_call_sites(text)
                traces.append({"initializer": row["slot"], "target": row["target"],
                               "function": hex(start), "function_size": end - start,
                               "status": "disassembled", **calls})
            except RuntimeError as exc:
                traces.append({"initializer": row["slot"], "target": row["target"],
                               "function": hex(start), "status": "disassembly_failed",
                               "error": str(exc)[:500]})
    return {"image": label, "initializer_count": len(init_report["initializers"]),
            "traces": traces}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ipa", required=True, type=Path)
    parser.add_argument("--objdump", default="/usr/bin/llvm-objdump")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    results = []
    with tempfile.TemporaryDirectory(prefix="initializer-call-audit-") as temp:
        with zipfile.ZipFile(args.ipa) as archive:
            members = set(archive.namelist())
            for label, member in TARGETS.items():
                if member not in members:
                    raise SystemExit(f"required Mach-O image missing: {member}")
                image = Path(temp) / label
                image.write_bytes(archive.read(member))
                results.append(trace_image(label, image, args.objdump))
    report = {"scope": "initializer function call-site inventory; not runtime reachability proof",
              **summarize_report(results), "images": results}
    output = json.dumps(report, indent=2) + "\n"
    print(output, end="")
    if args.json:
        args.json.write_text(output, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
