#!/usr/bin/env python3
"""Read-only audit of Encore's standalone UIKit plug-in bootstrap in an IPA."""
from __future__ import annotations
import argparse, hashlib, json, plistlib, struct, zipfile
from typing import Any

LC_SEGMENT_64 = 0x19
LC_SYMTAB = 0x2
LC_BUILD_VERSION = 0x32
S_INIT_FUNC_OFFSETS = 0x16
N_STAB = 0xE0
N_TYPE = 0x0E
INPUT_SELECTORS = {
    "inlinePredictionType", "setInlinePredictionType:",
    "keyboardDismissPadding", "setKeyboardDismissPadding:",
    "usesBottomSafeArea", "setUsesBottomSafeArea:",
    "writingToolsBehavior", "setWritingToolsBehavior:",
    "isWritingToolsActive", "caretTransformForPosition:",
    "performPrimaryAction", "attributedStringWithAttachment:attributes:",
    "withScrollIndicatorsShownForContentOffsetChanges:",
}

def _version(value: int) -> str:
    return f"{(value >> 16) & 0xffff}.{(value >> 8) & 0xff}.{value & 0xff}"

def version_tuple(value: str | None) -> tuple[int, int, int]:
    if not value:
        return (0, 0, 0)
    parts = value.split(".")
    if not 1 <= len(parts) <= 3 or any(not p.isdigit() for p in parts):
        return (0, 0, 0)
    nums = [int(p) for p in parts] + [0] * (3 - len(parts))
    if nums[0] > 65535 or any(x > 255 for x in nums[1:]):
        return (0, 0, 0)
    return tuple(nums)

def parse_macho(data: bytes) -> dict[str, Any]:
    if len(data) < 32:
        raise ValueError("truncated Mach-O header")
    magic, cpu = struct.unpack_from("<Ii", data, 0)
    if magic != 0xFEEDFACF or cpu != 0x0100000C:
        raise ValueError("expected thin little-endian arm64 Mach-O")
    ncmds, sizeofcmds = struct.unpack_from("<II", data, 16)
    command_end = 32 + sizeofcmds
    if command_end > len(data):
        raise ValueError("load commands exceed Mach-O file")
    sections: list[dict[str, Any]] = []
    symtab = None
    min_os = []
    cursor = 32
    for _ in range(ncmds):
        if cursor + 8 > command_end:
            raise ValueError("truncated load command")
        cmd, cmdsize = struct.unpack_from("<II", data, cursor)
        if cmdsize < 8 or cursor + cmdsize > command_end:
            raise ValueError("invalid load command size")
        if cmd == LC_SEGMENT_64:
            if cmdsize < 72:
                raise ValueError("short LC_SEGMENT_64")
            segname = data[cursor + 8:cursor + 24].split(b"\0", 1)[0].decode("ascii", "replace")
            nsects = struct.unpack_from("<I", data, cursor + 64)[0]
            if 72 + nsects * 80 > cmdsize:
                raise ValueError("section table exceeds LC_SEGMENT_64")
            for index in range(nsects):
                pos = cursor + 72 + index * 80
                sectname = data[pos:pos + 16].split(b"\0", 1)[0].decode("ascii", "replace")
                section_seg = data[pos + 16:pos + 32].split(b"\0", 1)[0].decode("ascii", "replace") or segname
                addr, size, offset = struct.unpack_from("<QQI", data, pos + 32)
                flags = struct.unpack_from("<I", data, pos + 64)[0]
                if offset + size > len(data) and size:
                    raise ValueError(f"section {section_seg},{sectname} exceeds file")
                sections.append({"segment": section_seg, "name": sectname, "addr": addr,
                                 "size": size, "offset": offset, "flags": flags})
        elif cmd == LC_SYMTAB:
            symtab = struct.unpack_from("<IIII", data, cursor + 8)
        elif cmd == LC_BUILD_VERSION and cmdsize >= 24:
            platform, minimum, sdk, _ = struct.unpack_from("<IIII", data, cursor + 8)
            min_os.append({"platform": platform, "minimum": _version(minimum), "sdk": _version(sdk)})
        cursor += cmdsize
    symbols: dict[int, list[str]] = {}
    if symtab:
        symoff, nsyms, stroff, strsize = symtab
        if symoff + nsyms * 16 > len(data) or stroff + strsize > len(data):
            raise ValueError("symbol table exceeds file")
        for index in range(nsyms):
            pos = symoff + index * 16
            strx, n_type, _sect, _desc, value = struct.unpack_from("<IBBHQ", data, pos)
            if n_type & N_STAB or not (n_type & N_TYPE) or strx >= strsize:
                continue
            end = data.find(b"\0", stroff + strx, stroff + strsize)
            if end < 0:
                continue
            name = data[stroff + strx:end].decode("utf-8", "replace")
            if name:
                symbols.setdefault(value, []).append(name)
    init_offsets = []
    for section in sections:
        if section["name"] != "__init_offsets" or (section["flags"] & 0xff) != S_INIT_FUNC_OFFSETS:
            continue
        if section["size"] % 4:
            raise ValueError("__init_offsets size is not a multiple of four")
        raw = data[section["offset"]:section["offset"] + section["size"]]
        for offset in range(0, len(raw), 4):
            value = struct.unpack_from("<I", raw, offset)[0]
            init_offsets.append({"offset": value, "symbols": symbols.get(value, [])})
    strings: dict[str, set[str]] = {}
    for section in sections:
        if section["name"] not in {"__objc_methname", "__cstring"}:
            continue
        raw = data[section["offset"]:section["offset"] + section["size"]]
        strings.setdefault(section["name"], set()).update(
            item.decode("utf-8", "replace") for item in raw.split(b"\0") if item
        )
    return {"min_os": min_os, "sections": sections, "symbols": symbols,
            "initializers": init_offsets, "strings": strings}

def audit(ipa_path: str, host_version: str = "16.2") -> dict[str, Any]:
    required = {
        "apps": "Payload/ChatGPT.app/Frameworks/e/EncoreApps16.dylib",
        "uikit": "Payload/ChatGPT.app/Frameworks/e/EncoreUIKit16.dylib",
        "chatgpt_framework": "Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT",
    }
    digest = hashlib.sha256()
    with open(ipa_path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    with zipfile.ZipFile(ipa_path) as archive:
        bad = archive.testzip()
        if bad:
            raise ValueError(f"corrupt ZIP member: {bad}")
        info = plistlib.loads(archive.read("Payload/ChatGPT.app/Info.plist"))
        parsed = {key: parse_macho(archive.read(path)) for key, path in required.items()}
    app_required = info.get("EncoreMinimumOSVersion") or info.get("MinimumOSVersion")
    host = version_tuple(host_version)
    required_tuple = version_tuple(app_required)
    identifier = info.get("CFBundleIdentifier", "")
    app_type = info.get("CFBundlePackageType")
    eligible = (host[0] == 16 and bool(identifier) and not identifier.startswith("com.apple.")
                and app_type == "APPL" and required_tuple > host)
    plugin_selectors = (parsed["uikit"]["strings"].get("__objc_methname", set())
                        | parsed["uikit"]["strings"].get("__cstring", set()))
    app_selectors = parsed["chatgpt_framework"]["strings"].get("__objc_methname", set())
    overlap = sorted(INPUT_SELECTORS & app_selectors & plugin_selectors)
    app_init_symbols = {name for entry in parsed["apps"]["initializers"] for name in entry["symbols"]}
    app_defined_symbols = {name for values in parsed["apps"]["symbols"].values() for name in values}
    app_cstrings = parsed["apps"]["strings"].get("__cstring", set())
    hook_probe_markers = {
        "/private/var/tmp/encore-no-hooks", "MSHookFunction",
        "libellekit.dylib", "libsubstrate.dylib", "/usr/lib/libellekit*",
        "/usr/lib/libsubstrate*",
    }
    hook_probe_strings = sorted(hook_probe_markers & app_cstrings)
    font_scaled_symbol = any("FontV6scaled2by" in name for name in app_defined_symbols)
    app_framework_font_scaled_import = any(
        "FontV6scaled2by" in name
        for values in parsed["chatgpt_framework"]["symbols"].values() for name in values
    )
    def named_initializers(key: str) -> list[dict[str, Any]]:
        return [{"offset": hex(entry["offset"]), "symbols": entry["symbols"]}
                for entry in parsed[key]["initializers"]]
    return {
        "ipa_sha256": digest.hexdigest(),
        "bundle": {"identifier": identifier, "package_type": app_type,
                   "minimum_os": info.get("MinimumOSVersion"),
                   "encore_original_minimum_os": info.get("EncoreMinimumOSVersion"),
                   "host_version_tested_for_metadata_gate": host_version,
                   "metadata_gate_passes_for_ios16_host": eligible},
        "binaries": {
            "EncoreApps16": {"min_os": parsed["apps"]["min_os"],
                             "initializers": named_initializers("apps"),
                             "standalone_loader_initializer_present": any(
                                 "_encoreLoadBeside" in x["symbols"] for x in parsed["apps"]["initializers"]),
                             "symbol_names_initializer_present": "_EncoreInstallSymbolNames" in app_init_symbols,
                             "symbol_transforms_initializer_present": "_EncoreInstallSymbolTransforms" in app_init_symbols,
                             "missing_uikit_selectors_initializer_present": "_installMissingUIKitSelectors" in app_init_symbols,
                             "hook_probe_strings": hook_probe_strings,
                             "font_scaled_implementation_present": font_scaled_symbol,
                             "chatgpt_framework_imports_font_scaled": app_framework_font_scaled_import},
            "EncoreUIKit16": {"min_os": parsed["uikit"]["min_os"],
                             "initializers": named_initializers("uikit"),
                             "activation_initializer_present": any(
                                 "_activate" in x["symbols"] for x in parsed["uikit"]["initializers"])},
        },
        "chatgpt_framework_selector_overlap": overlap,
        "runtime_load_success_proven": False,
    }

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa")
    parser.add_argument("--host-version", default="16.2")
    parser.add_argument("--json")
    args = parser.parse_args()
    result = audit(args.ipa, args.host_version)
    output = json.dumps(result, indent=2, sort_keys=True)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            f.write(output + "\n")
    print(output)

if __name__ == "__main__":
    main()
