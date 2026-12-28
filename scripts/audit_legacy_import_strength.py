#!/usr/bin/env python3
"""Summarize strong/weak chained imports and bind sites for legacy-OS blockers.

This is a read-only IPA audit. It does not rewrite Mach-O files or infer that a
strong import is necessarily executed during launch.
"""
from __future__ import annotations

import argparse
import json
import zipfile
from collections import Counter
from pathlib import Path
import struct

try:
    from .audit_chained_imports import parse_chained_imports, decode_chained_bind_sites
except ImportError:  # direct script execution from the scripts directory
    from audit_chained_imports import parse_chained_imports, decode_chained_bind_sites

TARGETS = {
    "AppIntents": {"ios15": True, "ios16_2": False},
    "ActivityKit": {"ios15": True, "ios16_2": False},
    "FinanceKit": {"ios15": True, "ios16_2": True},
    "MarketplaceKit": {"ios15": True, "ios16_2": True},
    "libswiftObservation.dylib": {"ios15": True, "ios16_2": True},
}
LC_LOAD_DYLIB = 0x0C
LC_LAZY_LOAD_DYLIB = 0x20
LC_LOAD_WEAK_DYLIB = 0x80000018
LC_REEXPORT_DYLIB = 0x8000001F
LC_LOAD_UPWARD_DYLIB = 0x80000023
DYLIB_LOAD_COMMANDS = {
    LC_LOAD_DYLIB: ("LC_LOAD_DYLIB", "strong"),
    LC_LAZY_LOAD_DYLIB: ("LC_LAZY_LOAD_DYLIB", "deferred"),
    LC_LOAD_WEAK_DYLIB: ("LC_LOAD_WEAK_DYLIB", "weak"),
    LC_REEXPORT_DYLIB: ("LC_REEXPORT_DYLIB", "strong"),
    LC_LOAD_UPWARD_DYLIB: ("LC_LOAD_UPWARD_DYLIB", "strong"),
}
IMAGES = {
    "main": "Payload/ChatGPT.app/ChatGPT",
    "ChatGPT.framework": "Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT",
    "OpenAIXPlat.framework": "Payload/ChatGPT.app/Frameworks/OpenAIXPlat.framework/OpenAIXPlat",
}


def basename(library: str) -> str:
    return library.rsplit("/", 1)[-1]



def parse_dylib_load_commands(raw: bytes) -> list[dict]:
    """Read dylib load-command strength separately from per-symbol weak imports."""
    if len(raw) < 32:
        raise ValueError("file is too small for a Mach-O header")
    magic, cpu_type, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from("<IiiIIIII", raw, 0)
    if magic != 0xFEEDFACF or cpu_type != 0x0100000C:
        raise ValueError("only thin little-endian arm64 Mach-O images are supported")
    command_end = 32 + sizeofcmds
    if command_end > len(raw):
        raise ValueError("load-command region extends beyond file")
    records = []
    cursor = 32
    for _ in range(ncmds):
        if cursor + 8 > command_end:
            raise ValueError("truncated load command header")
        command, command_size = struct.unpack_from("<II", raw, cursor)
        if command_size < 8 or cursor + command_size > command_end:
            raise ValueError("malformed load command size")
        if command in DYLIB_LOAD_COMMANDS:
            if command_size < 24:
                raise ValueError("truncated dylib load command")
            name_offset = struct.unpack_from("<I", raw, cursor + 8)[0]
            if name_offset >= command_size:
                raise ValueError("dylib name offset outside load command")
            start = cursor + name_offset
            end = raw.find(b"\0", start, cursor + command_size)
            if end < 0:
                raise ValueError("unterminated dylib install name")
            command_name, strength = DYLIB_LOAD_COMMANDS[command]
            install_name = raw[start:end].decode("utf-8", "replace")
            records.append({
                "install_name": install_name,
                "library": basename(install_name),
                "command": command_name,
                "load_strength": strength,
            })
        cursor += command_size
    return records


def summarize_load_commands(records: list[dict]) -> dict:
    counts = Counter()
    commands = {}
    install_names = {}
    for item in records:
        name = item["library"]
        if name not in TARGETS:
            continue
        strength = item["load_strength"]
        counts[(name, strength)] += 1
        commands.setdefault(name, []).append(item["command"])
        install_names.setdefault(name, []).append(item["install_name"])
    return {
        name: {
            "strong_dylib_load_commands": counts[(name, "strong")],
            "weak_dylib_load_commands": counts[(name, "weak")],
            "deferred_dylib_load_commands": counts[(name, "deferred")],
            "load_command_types": sorted(commands.get(name, [])),
            "install_names": sorted(install_names.get(name, [])),
        }
        for name in TARGETS
        if name in commands
    }


def summarize_records(import_records: list[dict], bind_sites: list[dict]) -> dict:
    import_counts = Counter()
    symbols = {}
    for item in import_records:
        name = basename(item["library"])
        if name not in TARGETS:
            continue
        weak = bool(item["weak_import"])
        import_counts[(name, weak)] += 1
        symbols.setdefault((name, weak), []).append(item["symbol"])

    bind_counts = Counter()
    for item in bind_sites:
        name = basename(item["library"])
        if name in TARGETS:
            bind_counts[(name, bool(item["weak_import"]))] += 1

    # Preserve exact symbol -> chained bind-site mapping so later code-level
    # audits can inspect concrete VM addresses and file offsets, not just totals.
    sites_by_library_and_symbol = {}
    for site in bind_sites:
        library = basename(site["library"])
        if library not in TARGETS or not site.get("symbol"):
            continue
        key = (library, site["symbol"], bool(site["weak_import"]))
        entry = sites_by_library_and_symbol.setdefault(key, {
            "bind_site_count": 0,
            "vm_addresses": [],
            "file_offsets": [],
            "segments": [],
        })
        entry["bind_site_count"] += 1
        if site.get("vm_address") is not None:
            entry["vm_addresses"].append(site["vm_address"])
        if site.get("file_offset") is not None:
            entry["file_offsets"].append(site["file_offset"])
        if site.get("segment") is not None:
            entry["segments"].append(site["segment"])

    result = {}
    for name, os_flags in TARGETS.items():
        strong_imports = import_counts[(name, False)]
        weak_imports = import_counts[(name, True)]
        strong_sites = bind_counts[(name, False)]
        weak_sites = bind_counts[(name, True)]
        if not (strong_imports or weak_imports or strong_sites or weak_sites):
            continue
        strong_symbols = sorted(set(symbols.get((name, False), [])))
        weak_symbols = sorted(set(symbols.get((name, True), [])))
        result[name] = {
            "missing_on_ios15": os_flags["ios15"],
            "missing_on_ios16_2": os_flags["ios16_2"],
            "strong_import_records": strong_imports,
            "weak_import_records": weak_imports,
            "strong_bind_sites": strong_sites,
            "weak_bind_sites": weak_sites,
            "unique_strong_symbols": len(strong_symbols),
            "unique_weak_symbols": len(weak_symbols),
            "sample_strong_symbols": strong_symbols[:12],
            "sample_weak_symbols": weak_symbols[:12],
            # Full deterministic inventory is needed before designing weak-import
            # rewrites or compatibility shims; samples alone are insufficient.
            "strong_symbols": strong_symbols,
            "weak_symbols": weak_symbols,
            "symbols_present_as_both_strong_and_weak": sorted(
                set(strong_symbols).intersection(weak_symbols)
            ),
            "symbol_bind_sites": {
                symbol: {
                    "weak_import": weak,
                    **sites_by_library_and_symbol.get((name, symbol, weak), {
                        "bind_site_count": 0, "vm_addresses": [],
                        "file_offsets": [], "segments": [],
                    }),
                }
                for weak, symbol_list in ((False, strong_symbols), (True, weak_symbols))
                for symbol in symbol_list
            },
            "symbol_families": {
                "objc_runtime_or_selector": sum(
                    1 for symbol in set(strong_symbols)
                    if symbol.startswith(("_OBJC_", "_objc_"))
                ),
                "swift_mangled": sum(
                    1 for symbol in set(strong_symbols)
                    if symbol.startswith(("$s", "_$s", "$S", "_$S"))
                ),
                "c_or_other": sum(
                    1 for symbol in set(strong_symbols)
                    if not symbol.startswith(("_OBJC_", "_objc_", "$s", "_$s", "$S", "_$S"))
                ),
            },
            "interpretation": (
                "strong imports require resolution; weak imports may resolve absent, "
                "but every call path still needs availability-safe handling"
            ),
        }
    return result


def summarize_image(raw: bytes) -> dict:
    imports_result = parse_chained_imports(raw)
    if not imports_result.get("supported"):
        return {"supported": False, "reason": imports_result.get("reason"), "targets": {}}
    bind_result = decode_chained_bind_sites(raw, imports_result["imports"])
    load_commands = parse_dylib_load_commands(raw)
    return {
        "supported": True,
        "imports_format": imports_result.get("imports_format"),
        "bind_site_count": bind_result.get("bind_site_count"),
        "unsupported_pointer_formats": bind_result.get("unsupported_pointer_formats", []),
        "invalid_import_ordinal_count": bind_result.get("invalid_import_ordinal_count", 0),
        "dylib_load_commands": summarize_load_commands(load_commands),
        "targets": summarize_records(imports_result["imports"], bind_result.get("bind_sites", [])),
    }

def audit_ipa(path: Path) -> dict:
    report = {
        "ipa": path.name,
        "scope": "chained import and bind-site strength only; not a dyld emulator or runtime launch proof",
        "images": {},
    }
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        for label, member in IMAGES.items():
            if member not in names:
                report["images"][label] = {"supported": False, "reason": "image_missing_from_ipa"}
                continue
            report["images"][label] = summarize_image(archive.read(member))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    report = audit_ipa(args.ipa)
    print(json.dumps(report, indent=2))
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    valid = all(
        image.get("supported")
        and image.get("invalid_import_ordinal_count", 0) == 0
        and not image.get("unsupported_pointer_formats")
        for image in report["images"].values()
    )
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
