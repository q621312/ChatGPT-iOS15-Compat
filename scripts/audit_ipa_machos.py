#!/usr/bin/env python3
"""Read-only Mach-O/fixup audit of the original ChatGPT IPA release asset."""
from __future__ import annotations

import argparse
import hashlib
import json
import plistlib
import struct
import zipfile
from collections import Counter
from pathlib import PurePosixPath

try:
    from scripts.dyld_bind_decoder import inspect_macho_bytes
except ModuleNotFoundError:  # direct execution from the scripts/ directory
    from dyld_bind_decoder import inspect_macho_bytes

ARM64 = 0x0100000C
THIN64_LE = b"\xcf\xfa\xed\xfe"
FAT_MAGICS = {b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca",
              b"\xca\xfe\xba\xbf", b"\xbf\xba\xfe\xca"}
RELEASE_URL = (
    "https://github.com/q621312/ChatGPT-iOS15-Compat/releases/"
    "download/v1.0.0/ChatGPT_1.2026.342.ipa"
)
RELEASE_SHA256 = "cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286"


def app_executables(archive: zipfile.ZipFile) -> dict[str, str]:
    found: dict[str, str] = {}
    for name in archive.namelist():
        if not name.endswith(".app/Info.plist"):
            continue
        parent = str(PurePosixPath(name).parent)
        try:
            info = plistlib.loads(archive.read(name))
            executable = info.get("CFBundleExecutable")
            if executable:
                found[parent + "/" + executable] = parent
        except Exception as exc:
            found[parent] = "INFO_PLIST_ERROR:" + str(exc)
    return found


def audit(ipa_path: str) -> dict:
    ipa_hash = hashlib.sha256()
    with open(ipa_path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            ipa_hash.update(chunk)
    actual_hash = ipa_hash.hexdigest()
    if actual_hash != RELEASE_SHA256:
        raise ValueError(
            f"IPA SHA-256 mismatch: expected {RELEASE_SHA256}, got {actual_hash}"
        )

    images = []
    unsupported = []
    errors = []
    symbol_totals: Counter[tuple[str, str, bool]] = Counter()
    with zipfile.ZipFile(ipa_path) as archive:
        executable_map = app_executables(archive)
        main_app_execs = [
            executable for executable, app_dir in executable_map.items()
            if app_dir.startswith("Payload/") and app_dir.count("/") == 1
        ]
        main_executable = main_app_execs[0] if len(main_app_execs) == 1 else None

        for info in archive.infolist():
            if info.is_dir() or info.file_size < 4:
                continue
            path = info.filename
            if not path.startswith("Payload/"):
                continue
            with archive.open(info) as stream:
                magic = stream.read(4)
                if magic != THIN64_LE and magic not in FAT_MAGICS and magic not in (
                    b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xce",
                    b"\xfe\xed\xfa\xcf",
                ):
                    continue
                data = magic + stream.read()
            if magic != THIN64_LE:
                unsupported.append({
                    "path": path, "size": info.file_size,
                    "magic": magic.hex(),
                    "reason": "fat/universal, 32-bit, or non-little-endian Mach-O; slice selection not implemented",
                })
                continue
            if len(data) < 8:
                errors.append({"path": path, "error": "truncated Mach-O header"})
                continue
            cpu, subtype = struct.unpack_from("<ii", data, 4)
            if cpu != ARM64:
                unsupported.append({
                    "path": path, "size": info.file_size, "cpu_type": cpu,
                    "cpu_subtype": subtype, "reason": "not arm64",
                })
                continue
            try:
                report = inspect_macho_bytes(data)
                slots = report.get("fixup_slots", [])
                for slot in slots:
                    symbol = slot.get("symbol")
                    if symbol:
                        symbol_totals[(
                            slot.get("library", "UNKNOWN"),
                            symbol,
                            bool(slot.get("weak_import", False)),
                        )] += 1
                images.append({
                    "path": path,
                    "size": info.file_size,
                    "cpu_type": cpu,
                    "cpu_subtype": subtype,
                    "classic_bind_count": report["classic_bind_count"],
                    "classic_bind_errors": report.get("classic_bind_errors", []),
                    "chained_import_count": report["chained_import_count"],
                    "chained_pointer_count": report["chained_pointer_count"],
                    "chained_bind_slot_count": report["chained_bind_slot_count"],
                    "chained_rebase_slot_count": report["chained_rebase_slot_count"],
                    "chained_pointer_walk_error": report.get("chained_pointer_walk_error"),
                    "fixup_slot_count": report["fixup_slot_count"],
                    "duplicate_slot_count": report["duplicate_slot_count"],
                    "dylibs_in_ordinal_order": report["dylibs_in_ordinal_order"],
                    "fixup_formats_seen": report["fixup_formats_seen"],
                    "fixup_slots": slots,
                })
            except Exception as exc:
                errors.append({"path": path, "size": info.file_size,
                               "error": type(exc).__name__ + ": " + str(exc)})

    main_parsed = any(row["path"] == main_executable for row in images)
    summary = {
        "release_url": RELEASE_URL,
        "ipa_sha256": actual_hash,
        "main_app_executable": main_executable,
        "main_app_executable_parsed": main_parsed,
        "macho_images_parsed": len(images),
        "macho_images_unsupported": len(unsupported),
        "macho_images_with_errors": len(errors),
        "classic_bind_slots": sum(row["classic_bind_count"] for row in images),
        "classic_bind_stream_errors": sum(
            len(row.get("classic_bind_errors", [])) for row in images
        ),
        "chained_bind_slots": sum(row["chained_bind_slot_count"] for row in images),
        "chained_rebase_slots": sum(row["chained_rebase_slot_count"] for row in images),
        "all_fixup_slots": sum(row["fixup_slot_count"] for row in images),
        "duplicate_slot_entries": sum(row["duplicate_slot_count"] for row in images),
        "unique_import_library_symbol_pairs": len(symbol_totals),
    }
    symbol_rows = [
        {"library": library, "symbol": symbol, "weak_import": weak, "slot_count": count}
        for (library, symbol, weak), count in sorted(symbol_totals.items())
    ]
    return {
        "schema_version": 1,
        "scope": "read-only IPA archive scan; thin little-endian arm64 Mach-O images only",
        "summary": summary,
        "images": images,
        "unsupported_images": unsupported,
        "errors": errors,
        "symbol_slot_totals": symbol_rows,
        "binary_mutated": False,
        "ipa_included_in_report": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ipa", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    report = audit(args.ipa)
    with open(args.output, "w", encoding="utf-8") as output:
        json.dump(report, output, indent=2, sort_keys=True)
        output.write("\n")
    print(json.dumps(report["summary"], indent=2, sort_keys=True))
    if report["errors"]:
        print("Mach-O parse errors (retained in JSON report):")
        print(json.dumps(report["errors"], indent=2, sort_keys=True))
    pointer_warnings = [
        {"path": row["path"], "error": row["chained_pointer_walk_error"]}
        for row in report["images"] if row.get("chained_pointer_walk_error")
    ]
    if pointer_warnings:
        print("Chained pointer walks not fully supported (retained in JSON report):")
        print(json.dumps(pointer_warnings, indent=2, sort_keys=True))
    if not report["summary"]["main_app_executable_parsed"]:
        raise SystemExit("main ChatGPT app executable was not parsed")
    # Unsupported formats and isolated image errors are surfaced in the report;
    # they do not discard the verified partial inventory or prevent artifact upload.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
