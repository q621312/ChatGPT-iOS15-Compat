#!/usr/bin/env python3
"""Read dyld chained-fixup import tables from thin arm64 Mach-O images.

This reports symbol-level import records and their dylib ordinals. It does not
resolve every bind site or emulate dyld; classic bind-opcode-only images are
reported as unsupported/absent rather than silently treated as having no imports.
"""
from __future__ import annotations

import argparse
import json
import struct
import zlib
from collections import Counter
from pathlib import Path

DYLIB_COMMANDS = {0x0C, 0x80000018, 0x8000001F, 0x80000023, 0x20}
LC_DYLD_CHAINED_FIXUPS = 0x80000034


def _library_ordinal(value: int, bits: int) -> int:
    """Decode dyld's three reserved negative ordinals; keep other values unsigned."""
    mask = (1 << bits) - 1
    value &= mask
    special = {mask: -1, mask - 1: -2, mask - 2: -3}
    return special.get(value, value)


def parse_chained_imports(raw: bytes) -> dict:
    if len(raw) < 32:
        raise ValueError("file is too small for a Mach-O header")
    magic, cpu_type, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from("<IiiIIIII", raw, 0)
    if magic != 0xFEEDFACF or cpu_type != 0x0100000C:
        raise ValueError("only thin little-endian arm64 Mach-O images are supported")
    command_end = 32 + sizeofcmds
    if command_end > len(raw):
        raise ValueError("load-command region extends beyond file")

    dylibs: list[str] = []
    fixups = None
    cursor = 32
    for _ in range(ncmds):
        if cursor + 8 > command_end:
            raise ValueError("truncated load command header")
        command, command_size = struct.unpack_from("<II", raw, cursor)
        if command_size < 8 or cursor + command_size > command_end:
            raise ValueError("malformed load command size")
        if command in DYLIB_COMMANDS and command_size >= 24:
            name_offset = struct.unpack_from("<I", raw, cursor + 8)[0]
            if name_offset >= command_size:
                raise ValueError("dylib name offset outside load command")
            start = cursor + name_offset
            end = raw.find(b"\0", start, cursor + command_size)
            if end < 0:
                raise ValueError("unterminated dylib install name")
            dylibs.append(raw[start:end].decode("utf-8", "replace"))
        elif command == LC_DYLD_CHAINED_FIXUPS:
            if command_size < 16:
                raise ValueError("truncated chained-fixups load command")
            dataoff, datasize = struct.unpack_from("<II", raw, cursor + 8)
            fixups = (dataoff, datasize)
        cursor += command_size

    if fixups is None:
        return {"supported": False, "reason": "LC_DYLD_CHAINED_FIXUPS is absent",
                "dylibs": dylibs, "imports": []}
    dataoff, datasize = fixups
    end = dataoff + datasize
    if datasize < 28 or end > len(raw):
        raise ValueError("chained-fixups payload is truncated")
    version, _starts_off, imports_off, symbols_off, count, imports_format, symbols_format = struct.unpack_from(
        "<7I", raw, dataoff
    )
    if version != 0:
        raise ValueError(f"unsupported chained-fixups version {version}")
    record_sizes = {1: 4, 2: 8, 3: 16}
    record_size = record_sizes.get(imports_format)
    if record_size is None:
        raise ValueError(f"unsupported chained imports format {imports_format}")
    imports_start = dataoff + imports_off
    symbols_start = dataoff + symbols_off
    if imports_start + count * record_size > end or symbols_start > end:
        raise ValueError("chained import or symbol pool exceeds payload")
    symbols = raw[symbols_start:end]
    if symbols_format == 1:
        symbols = zlib.decompress(symbols)
    elif symbols_format != 0:
        raise ValueError(f"unsupported chained symbols format {symbols_format}")

    imports = []
    for ordinal in range(count):
        pos = imports_start + ordinal * record_size
        if imports_format == 1:
            value = struct.unpack_from("<I", raw, pos)[0]
            library_ordinal = _library_ordinal(value & 0xFF, 8)
            weak = bool((value >> 8) & 1)
            name_offset = value >> 9
            addend = 0
        elif imports_format == 2:
            value, addend = struct.unpack_from("<Ii", raw, pos)
            library_ordinal = _library_ordinal(value & 0xFF, 8)
            weak = bool((value >> 8) & 1)
            name_offset = value >> 9
        else:
            value, addend = struct.unpack_from("<Qq", raw, pos)
            library_ordinal = _library_ordinal(value & 0xFFFF, 16)
            weak = bool((value >> 16) & 1)
            name_offset = value >> 32
        if name_offset >= len(symbols):
            raise ValueError(f"symbol name offset {name_offset} outside symbol pool")
        name_end = symbols.find(b"\0", name_offset)
        if name_end < 0:
            raise ValueError("unterminated chained import symbol")
        symbol = symbols[name_offset:name_end].decode("utf-8", "replace")
        if library_ordinal == 0:
            library = "SELF"
        elif library_ordinal == -1:
            library = "MAIN_EXECUTABLE"
        elif library_ordinal == -2:
            library = "FLAT_LOOKUP"
        elif library_ordinal == -3:
            library = "WEAK_LOOKUP"
        elif 1 <= library_ordinal <= len(dylibs):
            library = dylibs[library_ordinal - 1]
        else:
            library = f"UNKNOWN_ORDINAL_{library_ordinal}"
        imports.append({
            "ordinal": ordinal, "library_ordinal": library_ordinal,
            "library": library, "symbol": symbol, "weak_import": weak,
            "addend": addend,
        })
    counts = Counter((item["library"], item["weak_import"]) for item in imports)
    by_library = [
        {"library": library, "weak_import": weak, "count": n}
        for (library, weak), n in sorted(counts.items())
    ]
    return {
        "supported": True, "fixups_version": version,
        "imports_format": imports_format, "symbols_format": symbols_format,
        "imports_count": count, "dylibs": dylibs,
        "by_library": by_library, "imports": imports,
    }


def decode_chained_bind_sites(raw: bytes, imports: list[dict]) -> dict:
    """Walk supported arm64 chained-pointer pages and map bind sites to imports."""
    magic, cpu_type, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from("<IiiIIIII", raw, 0)
    if magic != 0xFEEDFACF or cpu_type != 0x0100000C:
        raise ValueError("bind-site walk supports thin little-endian arm64 Mach-O images only")
    command_end = 32 + sizeofcmds
    segments = []
    fixups = None
    cursor = 32
    for _ in range(ncmds):
        command, command_size = struct.unpack_from("<II", raw, cursor)
        if command_size < 8 or cursor + command_size > command_end:
            raise ValueError("malformed load command while reading bind sites")
        if command == 0x19 and command_size >= 72:
            name = raw[cursor + 8:cursor + 24].split(b"\0", 1)[0].decode("ascii", "replace")
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", raw, cursor + 24)
            segments.append({"name": name, "vmaddr": vmaddr, "vmsize": vmsize,
                             "fileoff": fileoff, "filesize": filesize})
        elif command == LC_DYLD_CHAINED_FIXUPS and command_size >= 16:
            dataoff, datasize = struct.unpack_from("<II", raw, cursor + 8)
            fixups = (dataoff, datasize)
        cursor += command_size
    if fixups is None:
        return {"supported": False, "reason": "LC_DYLD_CHAINED_FIXUPS is absent",
                "bind_sites": [], "unsupported_pointer_formats": []}

    dataoff, datasize = fixups
    payload_end = dataoff + datasize
    if datasize < 28 or payload_end > len(raw):
        raise ValueError("chained-fixups payload is truncated during bind-site walk")
    version, starts_offset, _, _, _, _, _ = struct.unpack_from("<7I", raw, dataoff)
    if version != 0:
        raise ValueError(f"unsupported chained-fixups version {version}")
    starts_base = dataoff + starts_offset
    if starts_base + 4 > payload_end:
        raise ValueError("chained starts table is outside fixups payload")
    segment_count = struct.unpack_from("<I", raw, starts_base)[0]
    if starts_base + 4 + segment_count * 4 > payload_end:
        raise ValueError("chained starts segment-offset table is truncated")

    supported_formats = {1, 2, 6, 9, 12}
    unsupported = Counter()
    bind_sites = []
    walked = 0
    for segment_index, segment in enumerate(segments):
        if segment_index >= segment_count:
            break
        info_offset = struct.unpack_from("<I", raw, starts_base + 4 + segment_index * 4)[0]
        if info_offset == 0:
            continue
        info = starts_base + info_offset
        if info + 22 > payload_end:
            raise ValueError("chained starts-in-segment header is truncated")
        info_size, page_size, pointer_format = struct.unpack_from("<IHH", raw, info)
        if info_size < 22 or info + info_size > payload_end or page_size == 0:
            raise ValueError("invalid chained starts-in-segment structure")
        page_count = struct.unpack_from("<H", raw, info + 20)[0]
        page_array = info + 22
        if page_array + page_count * 2 > info + info_size:
            raise ValueError("chained page-start array is truncated")
        if pointer_format not in supported_formats:
            unsupported[pointer_format] += 1
            continue
        stride = 8 if pointer_format in {1, 9, 12} else 4

        for page_index in range(page_count):
            start_value = struct.unpack_from("<H", raw, page_array + page_index * 2)[0]
            if start_value == 0xFFFF:
                continue
            starts = []
            if start_value & 0x8000:
                overflow_index = start_value & 0x7FFF
                while True:
                    pos = page_array + overflow_index * 2
                    if overflow_index < page_count or pos + 2 > info + info_size:
                        raise ValueError("chained multi-start overflow list is invalid")
                    entry = struct.unpack_from("<H", raw, pos)[0]
                    starts.append(entry & 0x7FFF)
                    overflow_index += 1
                    if entry & 0x8000:
                        break
            else:
                starts.append(start_value)

            for chain_start in starts:
                chain_offset = chain_start
                for _ in range(page_size // stride + 1):
                    if chain_offset >= page_size:
                        break
                    file_offset = segment["fileoff"] + page_index * page_size + chain_offset
                    if (file_offset + 8 > len(raw) or
                            file_offset + 8 > segment["fileoff"] + segment["filesize"]):
                        break
                    pointer = struct.unpack_from("<Q", raw, file_offset)[0]
                    if pointer_format in {2, 6}:
                        bind = bool(pointer >> 63)
                        ordinal = pointer & 0xFFFFFF
                        next_count = (pointer >> 51) & 0xFFF
                    else:
                        bind = bool((pointer >> 62) & 1)
                        ordinal_bits = 24 if pointer_format == 12 else 16
                        ordinal = pointer & ((1 << ordinal_bits) - 1)
                        next_count = (pointer >> 51) & 0x7FF
                    walked += 1
                    if bind:
                        imported = imports[ordinal] if ordinal < len(imports) else None
                        bind_sites.append({
                            "segment": segment["name"],
                            "vm_address": hex(segment["vmaddr"] + page_index * page_size + chain_offset),
                            "file_offset": hex(file_offset),
                            "import_ordinal": ordinal,
                            "library": imported["library"] if imported else "INVALID_IMPORT_ORDINAL",
                            "symbol": imported["symbol"] if imported else "",
                            "weak_import": imported["weak_import"] if imported else False,
                        })
                    if next_count == 0:
                        break
                    chain_offset += next_count * stride

    counts = Counter((site["library"], site["weak_import"]) for site in bind_sites)
    by_library = [
        {"library": library, "weak_import": weak, "count": count}
        for (library, weak), count in sorted(counts.items())
    ]
    return {
        "supported": True, "walked_pointer_count": walked,
        "bind_site_count": len(bind_sites),
        "bind_sites_by_library": by_library,
        "unsupported_pointer_formats": [
            {"pointer_format": fmt, "segment_count": count}
            for fmt, count in sorted(unsupported.items())
        ],
        "invalid_import_ordinal_count": sum(
            1 for site in bind_sites if site["library"] == "INVALID_IMPORT_ORDINAL"
        ),
        "bind_sites": bind_sites,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("macho", type=Path)
    parser.add_argument("--json", dest="json_path", type=Path)
    parser.add_argument("--show-library", action="append", default=[],
                        help="Print symbol imports for a dylib basename (repeatable)")
    parser.add_argument("--symbol-limit", type=int, default=80)
    args = parser.parse_args()
    try:
        result = parse_chained_imports(args.macho.read_bytes())
    except (OSError, ValueError, struct.error, zlib.error) as exc:
        parser.error(str(exc))
    if result["supported"]:
        result["bind_site_audit"] = decode_chained_bind_sites(args.macho.read_bytes(), result["imports"])
    print(json.dumps({k: v for k, v in result.items()
                       if k not in {"imports", "bind_site_audit"}}, indent=2))
    if "bind_site_audit" in result:
        audit = result["bind_site_audit"]
        print(json.dumps({k: v for k, v in audit.items() if k != "bind_sites"}, indent=2))
    for requested in args.show_library:
        selected = [item for item in result.get("imports", [])
                    if item["library"].rsplit("/", 1)[-1] == requested]
        print(f"\n[imports from {requested}] count={len(selected)}")
        for item in selected[:max(0, args.symbol_limit)]:
            weak = " weak" if item["weak_import"] else ""
            print(f"  {item['symbol']}{weak} addend={item['addend']}")
        if len(selected) > args.symbol_limit:
            print(f"  ... {len(selected) - args.symbol_limit} more symbols omitted")
        if "bind_site_audit" in result:
            sites = [site for site in result["bind_site_audit"]["bind_sites"]
                     if site["library"].rsplit("/", 1)[-1] == requested]
            locations = [site["vm_address"] + ":" + site["segment"] for site in sites[:12]]
            print(f"  bind_sites={len(sites)}; sample_locations=" + ", ".join(locations))
    if args.json_path:
        args.json_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0 if result["supported"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
