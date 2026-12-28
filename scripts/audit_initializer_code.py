#!/usr/bin/env python3
"""Disassemble resolved static initializer targets and summarize call edges.

The report contains function addresses, sizes, branch counts, and direct-call
targets only. It does not upload disassembly or executable bytes.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

try:
    from .audit_initializer_targets import TARGETS, write_json_report
except ImportError:  # direct script execution
    from audit_initializer_targets import TARGETS, write_json_report

ROOT = Path(__file__).resolve().parents[1]
DISASSEMBLER = ROOT / "scripts" / "disassemble_macho_functions.py"
HEADER_RE = re.compile(
    r"^## (0x[0-9a-fA-F]+) \((function|window)=(0x[0-9a-fA-F]+), size=(\d+)\)$"
)
ADDRESS_RE = re.compile(r"^\s*(?:0x)?([0-9a-fA-F]{8,16}):\s*(.*)$")
CALL_RE = re.compile(r"\b(bl|blr|br)\s+([^,;]+)", re.IGNORECASE)
DIRECT_TARGET_RE = re.compile(r"(?:#?)(0x[0-9a-fA-F]+)")


def parse_disassembly_output(output: str, requested: list[str]) -> list[dict]:
    """Summarize each requested target's containing function or fallback window."""
    records = []
    current = None
    by_target = {}
    for line in output.splitlines():
        header = HEADER_RE.match(line.strip())
        if header:
            target, kind, start, size = header.groups()
            current = {
                "target": target.lower(),
                "resolution": kind,
                "function_start": start.lower() if kind == "function" else None,
                "window_start": start.lower() if kind == "window" else None,
                "size_bytes": int(size),
                "instruction_count": 0,
                "bl_count": 0,
                "blr_count": 0,
                "br_count": 0,
                "direct_call_targets": [],
            }
            records.append(current)
            by_target[current["target"]] = current
            continue
        if current is None:
            continue
        match = ADDRESS_RE.match(line)
        if not match:
            continue
        current["instruction_count"] += 1
        assembly = match.group(2)
        columns = assembly.split("\\t")
        if len(columns) >= 2:
            assembly = " ".join(columns[-2:])
        call = CALL_RE.search(assembly)
        if not call:
            continue
        mnemonic, operand = call.groups()
        mnemonic = mnemonic.lower()
        current[mnemonic + "_count"] += 1
        if mnemonic == "bl":
            target_match = DIRECT_TARGET_RE.search(operand)
            if target_match:
                value = "0x" + format(int(target_match.group(1), 16), "x")
                if value not in current["direct_call_targets"]:
                    current["direct_call_targets"].append(value)
    for target in requested:
        normalized = "0x" + format(int(target, 0), "x")
        if normalized not in by_target:
            records.append({
                "target": normalized,
                "resolution": "unresolved",
                "function_start": None,
                "window_start": None,
                "size_bytes": 0,
                "instruction_count": 0,
                "bl_count": 0,
                "blr_count": 0,
                "br_count": 0,
                "direct_call_targets": [],
            })
    records.sort(key=lambda item: int(item["target"], 16))
    return records


def audit_image(label: str, image: Path, targets: list[str], objdump: str) -> list[dict]:
    if not targets:
        return []
    command = [
        sys.executable, str(DISASSEMBLER), str(image), *targets,
        "--objdump", objdump, "--max-bytes", "32768",
        "--containing-function", "--fallback-window", "128",
    ]
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=900)
    if result.returncode:
        raise RuntimeError(f"initializer disassembly failed for {label}")
    records = parse_disassembly_output(result.stdout, targets)
    if records and not any(record["instruction_count"] for record in records):
        raise RuntimeError(f"no instruction lines recognized for {label}; refusing empty call-edge report")
    for record in records:
        record["image"] = label
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ipa", required=True, type=Path)
    parser.add_argument("--initializer-json", required=True, type=Path)
    parser.add_argument("--objdump", required=True)
    parser.add_argument("--json", required=True, type=Path)
    args = parser.parse_args()

    init_report = json.loads(args.initializer_json.read_text(encoding="utf-8"))
    targets_by_image = {}
    for item in init_report["images"]:
        targets_by_image[item["image"]] = [
            row["target"] for row in item["initializers"]
            if row.get("status") == "resolved-text" and row.get("target")
        ]

    report = {
        "scope": "Static disassembly summary for resolved initializer targets; not runtime reachability proof.",
        "images": [],
    }
    with tempfile.TemporaryDirectory(prefix="initializer-code-") as temp:
        with zipfile.ZipFile(args.ipa) as archive:
            names = set(archive.namelist())
            for label in ("core", "platform"):
                member = TARGETS[label]
                if member not in names:
                    raise RuntimeError(f"required Mach-O image missing: {member}")
                image = Path(temp) / label
                image.write_bytes(archive.read(member))
                records = audit_image(label, image, targets_by_image.get(label, []), args.objdump)
                report["images"].append({
                    "image": label,
                    "requested_target_count": len(targets_by_image.get(label, [])),
                    "function_or_window_count": sum(r["resolution"] != "unresolved" for r in records),
                    "initializer_targets": records,
                })

    for item in report["images"]:
        resolved = item["function_or_window_count"]
        total = item["requested_target_count"]
        direct = sum(len(row["direct_call_targets"]) for row in item["initializer_targets"])
        indirect = sum(row["blr_count"] + row["br_count"] for row in item["initializer_targets"])
        print(f'[{item["image"]}] targets={total} disassembled={resolved} direct_calls={direct} indirect_branches={indirect}')
    write_json_report(report, args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
