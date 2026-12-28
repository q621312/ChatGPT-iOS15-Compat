#!/usr/bin/env python3
"""Map chained dyld bind slots back to ADRP/ADD/LDR instruction references.

This is a conservative static reference scan, not a complete ARM64 data-flow
engine: it recognizes common PC-relative address materialization patterns and
reports only exact matches to known dyld bind-slot addresses.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

try:
    from .audit_legacy_import_strength import IMAGES, audit_ipa
except ImportError:
    from audit_legacy_import_strength import IMAGES, audit_ipa

INSN_RE = re.compile(r"^\\s*([0-9a-fA-F]{6,16}):\\s*(.*?)\\s*$")
LABEL_RE = re.compile(r"^([0-9a-fA-F]{6,16}) <(.+)>:$")
ADRP_RE = re.compile(r"^adrp\\s+(x\\d+),\\s*#?(0x[0-9a-fA-F]+|[0-9]+)$", re.I)
ADD_RE = re.compile(r"^add\\s+(x\\d+),\\s*(x\\d+),\\s*#?(0x[0-9a-fA-F]+|[0-9]+)$", re.I)
LDR_RE = re.compile(r"^ldr\\s+(x\\d+),\\s*\\[\\s*(x\\d+)(?:\\s*,\\s*#?(0x[0-9a-fA-F]+|[0-9]+))?\\s*\\]$", re.I)
MOV_RE = re.compile(r"^mov\\s+(x\\d+),\\s*(x\\d+)$", re.I)


def split_assembly(line: str) -> str:
    # llvm-objdump may separate address/opcode bytes/assembly with tabs.
    if "\\t" in line:
        line = line.split("\\t")[-1]
    return line.strip().lower()


def parse_int(value: str | None) -> int:
    if value is None:
        return 0
    return int(value, 0)


def parse_instruction_references(lines, slot_metadata: dict[int, list[dict]]) -> dict:
    """Return exact slot references found in an llvm-objdump instruction stream."""
    hits = []
    registers: dict[str, int] = {}
    current_function = None
    instruction_count = 0
    for raw_line in lines:
        line = raw_line.strip()
        label = LABEL_RE.match(line)
        if label:
            current_function = label.group(2)
            registers.clear()
            continue
        match = INSN_RE.match(raw_line)
        if not match:
            continue
        address = int(match.group(1), 16)
        assembly = split_assembly(match.group(2))
        if not assembly:
            continue
        instruction_count += 1
        # Strip trailing comments without touching immediates.
        assembly = assembly.split(" // ", 1)[0].strip()
        adrp = ADRP_RE.match(assembly)
        if adrp:
            registers[adrp.group(1)] = parse_int(adrp.group(2)) & ~0xFFF
            continue
        add = ADD_RE.match(assembly)
        if add:
            dest, source, immediate = add.groups()
            if source in registers:
                registers[dest] = registers[source] + parse_int(immediate)
            else:
                registers.pop(dest, None)
            continue
        ldr = LDR_RE.match(assembly)
        if ldr:
            dest, base, displacement = ldr.groups()
            if base in registers:
                slot = registers[base] + parse_int(displacement)
                if slot in slot_metadata:
                    for meta in slot_metadata[slot]:
                        hits.append({
                            "instruction_address": hex(address),
                            "instruction": assembly,
                            "function": current_function,
                            "bind_slot_vm_address": hex(slot),
                            **meta,
                        })
            registers.pop(dest, None)
            continue
        mov = MOV_RE.match(assembly)
        if mov:
            dest, source = mov.groups()
            if source in registers:
                registers[dest] = registers[source]
            else:
                registers.pop(dest, None)
            continue
        # Conservative kill: any other instruction writing an X register
        # invalidates its tracked absolute address.
        first = re.match(r"^[a-z0-9.]+\\s+(x\\d+)\\b", assembly)
        if first:
            registers.pop(first.group(1), None)
    referenced = {int(hit["bind_slot_vm_address"], 16) for hit in hits}
    return {
        "instruction_count": instruction_count,
        "reference_count": len(hits),
        "referenced_slot_count": len(referenced),
        "unreferenced_bind_slot_count": len(set(slot_metadata) - referenced),
        "hits": hits,
    }


def build_slot_metadata(image_report: dict) -> dict[int, list[dict]]:
    slots: dict[int, list[dict]] = {}
    for framework, details in image_report.get("targets", {}).items():
        for symbol, binding in details.get("symbol_bind_sites", {}).items():
            for address in binding.get("vm_addresses", []):
                slot = int(address, 0)
                slots.setdefault(slot, []).append({
                    "framework": framework,
                    "symbol": symbol,
                    "weak_import": bool(binding.get("weak_import")),
                })
    return slots


def scan_image(objdump: str, image: Path, slots: dict[int, list[dict]]) -> dict:
    if not slots:
        return {"instruction_count": 0, "reference_count": 0,
                "referenced_slot_count": 0, "unreferenced_bind_slot_count": 0,
                "hits": []}
    command = [objdump, "--macho", "--disassemble", "--no-show-raw-insn",
               "--print-imm-hex", "--section=__text", str(image)]
    process = subprocess.Popen(command, text=True, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE)
    assert process.stdout is not None
    result = parse_instruction_references(process.stdout, slots)
    stderr = process.stderr.read() if process.stderr else ""
    returncode = process.wait()
    if returncode:
        raise RuntimeError(f"llvm-objdump failed ({returncode}): {stderr[-4000:]}")
    return result


def audit_ipa_bind_references(ipa: Path, objdump: str) -> dict:
    import_report = audit_ipa(ipa)
    report = {
        "scope": "Exact ADRP/ADD/LDR references to chained dyld bind slots in __text; not full ARM64 data-flow or runtime reachability proof.",
        "ipa": ipa.name,
        "images": [],
    }
    with tempfile.TemporaryDirectory(prefix="bind-slot-scan-") as temp:
        with zipfile.ZipFile(ipa) as archive:
            names = set(archive.namelist())
            for label, member in IMAGES.items():
                image_report = import_report["images"].get(label, {})
                slots = build_slot_metadata(image_report)
                if member not in names:
                    raise RuntimeError(f"required Mach-O image missing: {member}")
                image = Path(temp) / label.replace("/", "_")
                image.write_bytes(archive.read(member))
                scan = scan_image(objdump, image, slots)
                report["images"].append({
                    "image": label,
                    "target_bind_slot_count": len(slots),
                    **scan,
                })
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", type=Path)
    parser.add_argument("--objdump", required=True)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    report = audit_ipa_bind_references(args.ipa, args.objdump)
    args.json.write_text(json.dumps(report, indent=2) + "\\n", encoding="utf-8")
    for image in report["images"]:
        print(f'[{image["image"]}] slots={image["target_bind_slot_count"]} '
              f'references={image["reference_count"]} '
              f'referenced_slots={image["referenced_slot_count"]} '
              f'unreferenced_slots={image["unreferenced_bind_slot_count"]}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
