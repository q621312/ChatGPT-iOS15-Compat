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
    print(json.dumps({k: v for k, v in result.items() if k != "imports"}, indent=2))
    for requested in args.show_library:
        selected = [item for item in result.get("imports", [])
                    if item["library"].rsplit("/", 1)[-1] == requested]
        print(f"\n[imports from {requested}] count={len(selected)}")
        for item in selected[:max(0, args.symbol_limit)]:
            weak = " weak" if item["weak_import"] else ""
            print(f"  {item['symbol']}{weak} addend={item['addend']}")
        if len(selected) > args.symbol_limit:
            print(f"  ... {len(selected) - args.symbol_limit} more symbols omitted")
    if args.json_path:
        args.json_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0 if result["supported"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
