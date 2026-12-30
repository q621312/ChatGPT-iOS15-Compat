"""Fail-closed, read-only decoders for Mach-O dyld import metadata."""
from __future__ import annotations
import struct
import zlib


def _read_uleb_unbounded(data, pos):
    """Read a bounded ULEB operand while retaining its exact consumed range."""
    value = shift = 0
    start = pos
    while pos < len(data) and pos - start < 19:
        b = data[pos]; pos += 1
        value |= (b & 0x7f) << shift
        if not b & 0x80:
            return value, pos
        shift += 7
    raise ValueError("invalid or excessively long ULEB128")


def uleb(data, pos):
    value, end = _read_uleb_unbounded(data, pos)
    if value > 0xffffffffffffffff:
        raise ValueError("ULEB128 exceeds unsigned 64-bit range")
    return value, end


def sleb(data, pos):
    value = shift = 0
    while pos < len(data):
        b = data[pos]; pos += 1
        value |= (b & 0x7f) << shift
        shift += 7
        if not b & 0x80:
            if b & 0x40: value |= -(1 << shift)
            return value, pos
        if shift > 63: break
    raise ValueError("invalid SLEB128")


def signed(value, bits):
    sign = 1 << (bits - 1)
    return (value ^ sign) - sign


def ordinal_name(ordinal, dylibs):
    if ordinal == 0: return "SELF"
    if ordinal == -1: return "MAIN_EXECUTABLE"
    if ordinal == -2: return "FLAT_LOOKUP"
    if ordinal == -3: return "WEAK_LOOKUP"
    if 1 <= ordinal <= len(dylibs): return dylibs[ordinal - 1]
    return f"UNKNOWN_ORDINAL_{ordinal}"


def decode_bind_stream(data, segments, dylibs, stream_kind="bind", pointer_size=8,
                       tolerate_invalid=False, errors_out=None, recovery_out=None):
    """Decode classic dyld bind opcodes.

    Strict mode remains the default. Audit mode retains valid slots before
    malformed/out-of-range operations and resumes after a later segment reset.
    """
    if pointer_size not in (4, 8): raise ValueError("invalid pointer size")
    ordinal, symbol, flags, bind_type, addend = 0, None, 0, 1, 0
    seg_index, seg_offset = None, 0
    last_segment_set_opcode_offset = None
    out, pos, steps = [], 0, 0
    skipped_bind_operations = 0
    errors = errors_out if errors_out is not None else []

    def record_error(message, opcode_offset, opcode, **details):
        row = {"stream_kind": stream_kind, "stream_offset": opcode_offset,
               "opcode": opcode, "error": message}
        row.update(details)
        errors.append(row)

    def emit():
        if symbol is None or seg_index is None or seg_index >= len(segments):
            raise ValueError("bind uses unset symbol or segment")
        seg = segments[seg_index]
        if seg_offset < 0 or seg_offset + pointer_size > seg["vmsize"]:
            raise ValueError(
                "bind exceeds segment: stream={}, segment_index={}, segment={}, "
                "offset={:#x}, pointer_size={}, vmsize={:#x}".format(
                    stream_kind, seg_index, seg["name"], seg_offset,
                    pointer_size, seg["vmsize"]
                )
            )
        backed = seg_offset + pointer_size <= seg["filesize"]
        out.append({
            "stream_kind": stream_kind, "symbol": symbol, "symbol_flags": flags,
            "weak_import": bool(flags & 1), "library_ordinal": ordinal,
            "library": ordinal_name(ordinal, dylibs), "bind_type": bind_type,
            "addend": addend, "segment_index": seg_index,
            "segment": seg["name"], "segment_offset": seg_offset,
            "vm_address": seg["vmaddr"] + seg_offset,
            "file_offset": seg["fileoff"] + seg_offset if backed else None,
            "file_backed": backed,
        })

    def attempt_emit(opcode_offset, opcode):
        nonlocal skipped_bind_operations, seg_index, seg_offset
        if tolerate_invalid and seg_index is None:
            skipped_bind_operations += 1
            return
        try:
            emit()
        except ValueError as exc:
            if not tolerate_invalid: raise
            record_error(str(exc), opcode_offset, opcode)
            # A bind that does not fit the selected segment invalidates the
            # current address state; do not advance it or emit cascaded errors.
            seg_index, seg_offset = None, 0

    def add_delta(delta, opcode_offset, opcode, **details):
        nonlocal seg_offset, seg_index
        # Once the current segment state is invalid, ignore further address
        # arithmetic until a later SET_SEGMENT_AND_OFFSET establishes a new
        # bounded base. Accumulating deltas while invalid caused cascaded
        # uint64-overflow diagnostics in real dyld streams.
        if seg_index is None:
            return
        if delta < 0 or seg_offset + delta > 0xffffffffffffffff:
            if not tolerate_invalid:
                raise ValueError("bind segment offset exceeds unsigned 64-bit range")
            context_start = max(0, opcode_offset - 12)
            operand_size = len(details.get("operand_hex", "")) // 2
            context_end = min(len(data), opcode_offset + 1 + operand_size + 12)
            row_details = {"segment_index": seg_index,
                           "previous_segment_offset": seg_offset,
                           "delta": delta,
                           "last_segment_set_stream_offset": last_segment_set_opcode_offset,
                           "stream_context_start": context_start,
                           "stream_context_hex": data[context_start:context_end].hex()}
            if last_segment_set_opcode_offset is not None:
                reset_start = max(0, last_segment_set_opcode_offset - 8)
                reset_end = min(len(data), last_segment_set_opcode_offset + 18)
                row_details["last_segment_set_context_start"] = reset_start
                row_details["last_segment_set_context_hex"] = data[reset_start:reset_end].hex()
            row_details.update(details)
            record_error("bind segment offset exceeds unsigned 64-bit range",
                         opcode_offset, opcode, **row_details)
            seg_index, seg_offset = None, 0
            return

        next_offset = seg_offset + delta
        segment = segments[seg_index]
        if next_offset > segment["vmsize"]:
            if not tolerate_invalid:
                raise ValueError(
                    "bind segment offset exceeds segment: stream={}, segment={}, "
                    "offset={:#x}, vmsize={:#x}".format(
                        stream_kind, segment["name"], next_offset, segment["vmsize"]
                    )
                )
            row_details = {"segment_index": seg_index,
                           "segment": segment["name"],
                           "previous_segment_offset": seg_offset,
                           "delta": delta,
                           "resulting_segment_offset": next_offset,
                           "segment_vmsize": segment["vmsize"],
                           "last_segment_set_stream_offset": last_segment_set_opcode_offset}
            row_details.update(details)
            record_error("bind segment offset exceeds segment",
                         opcode_offset, opcode, **row_details)
            seg_index, seg_offset = None, 0
            return
        seg_offset = next_offset

    while pos < len(data):
        steps += 1
        if steps > max(1000000, len(data) * 32): raise ValueError("opcode limit exceeded")
        opcode_offset = pos
        byte = data[pos]; pos += 1
        op, imm = byte & 0xf0, byte & 0x0f
        if op == 0x00:
            if stream_kind == "lazy_bind" and pos < len(data):
                ordinal, symbol, flags, bind_type, addend = 0, None, 0, 1, 0
                seg_index, seg_offset = None, 0
                continue
            break
        if op == 0x10: ordinal = imm
        elif op == 0x20: ordinal, pos = uleb(data, pos)
        elif op == 0x30: ordinal = 0 if imm == 0 else imm - 16
        elif op == 0x40:
            flags = imm
            end = data.find(b"\0", pos)
            if end < 0: raise ValueError("unterminated symbol")
            symbol = data[pos:end].decode("utf-8", "strict"); pos = end + 1
        elif op == 0x50: bind_type = imm
        elif op == 0x60: addend, pos = sleb(data, pos)
        elif op == 0x70:
            last_segment_set_opcode_offset = opcode_offset
            seg_index = imm
            operand_offset = pos
            try:
                seg_offset, pos = uleb(data, pos)
            except ValueError as exc:
                if not tolerate_invalid: raise
                seg_offset, pos = _read_uleb_unbounded(data, pos)
                record_error(str(exc), opcode_offset, byte,
                             operand_offset=operand_offset,
                             operand_hex=data[operand_offset:pos].hex(),
                             decoded_operand=seg_offset)
                # The operand is intentionally not trusted after overflow.
                seg_index, seg_offset = None, 0
            if seg_index is not None and seg_index >= len(segments):
                if not tolerate_invalid: raise ValueError("segment index out of range")
                record_error("segment index out of range", opcode_offset, byte)
                seg_index = None
            elif seg_index is not None and seg_offset > segments[seg_index]["vmsize"]:
                if not tolerate_invalid:
                    raise ValueError("bind segment offset exceeds segment")
                record_error(
                    "bind segment offset exceeds segment", opcode_offset, byte,
                    segment_index=seg_index,
                    segment=segments[seg_index]["name"],
                    segment_offset=seg_offset,
                    segment_vmsize=segments[seg_index]["vmsize"],
                    operand_offset=operand_offset,
                    operand_hex=data[operand_offset:pos].hex(),
                )
                seg_index, seg_offset = None, 0
        elif op == 0x80:
            operand_offset = pos
            try:
                delta, pos = uleb(data, pos)
            except ValueError as exc:
                if not tolerate_invalid: raise
                delta, pos = _read_uleb_unbounded(data, pos)
                record_error(str(exc), opcode_offset, byte, operand_offset=operand_offset, operand_hex=data[operand_offset:pos].hex(), decoded_operand=delta)
                seg_index, seg_offset = None, 0
                continue
            add_delta(delta, opcode_offset, byte,
                      operand_offset=operand_offset,
                      operand_hex=data[operand_offset:pos].hex())
        elif op == 0x90:
            attempt_emit(opcode_offset, byte); add_delta(pointer_size, opcode_offset, byte)
        elif op == 0xa0:
            attempt_emit(opcode_offset, byte)
            delta, pos = uleb(data, pos)
            add_delta(pointer_size + delta, opcode_offset, byte)
        elif op == 0xb0:
            attempt_emit(opcode_offset, byte)
            add_delta(pointer_size + imm * pointer_size, opcode_offset, byte)
        elif op == 0xc0:
            count, pos = uleb(data, pos); skip, pos = uleb(data, pos)
            if count > 100000: raise ValueError("repeat count too large")
            for _ in range(count):
                attempt_emit(opcode_offset, byte)
                add_delta(pointer_size + skip, opcode_offset, byte)
        elif op == 0xd0: raise ValueError("threaded bind opcode unsupported")
        else: raise ValueError(f"unknown bind opcode {op:#x}")
    if recovery_out is not None:
        recovery_out.update({"skipped_bind_operations_after_invalid_offset": skipped_bind_operations,
                             "recovered_bind_slots": len(out)})
    return out


def decode_chained_imports(raw, dataoff, datasize, dylibs):
    """Decode chained import table records, not the pointer chains that reference them."""
    end = dataoff + datasize
    if dataoff < 0 or datasize < 28 or end > len(raw):
        raise ValueError("truncated chained-fixups payload")
    version, starts, imports, symbols_off, count, fmt, symbols_fmt = struct.unpack_from(
        "<7I", raw, dataoff)
    if version != 0: raise ValueError("unsupported chained-fixups version")
    if any(x >= datasize for x in (starts, imports, symbols_off)):
        raise ValueError("chained-fixups offset out of range")
    if symbols_fmt == 0: symbols = raw[dataoff + symbols_off:end]
    elif symbols_fmt == 1:
        try: symbols = zlib.decompress(raw[dataoff + symbols_off:end])
        except zlib.error as e: raise ValueError("invalid compressed symbol pool") from e
    else: raise ValueError("unsupported symbols format")
    stride = {1: 4, 2: 8, 3: 16}.get(fmt)
    if stride is None: raise ValueError("unsupported chained imports format")
    table = dataoff + imports
    if table + count * stride > end: raise ValueError("truncated chained import table")
    out = []
    for i in range(count):
        p = table + i * stride
        if fmt == 1:
            value = struct.unpack_from("<I", raw, p)[0]
            ordinal, weak, nameoff, addend = signed(value & 255, 8), bool((value >> 8) & 1), value >> 9, 0
        elif fmt == 2:
            value, addend = struct.unpack_from("<Ii", raw, p)
            ordinal, weak, nameoff = signed(value & 255, 8), bool((value >> 8) & 1), value >> 9
        else:
            value, addend = struct.unpack_from("<Qq", raw, p)
            ordinal, weak, nameoff = signed(value & 65535, 16), bool((value >> 16) & 1), value >> 32
        if nameoff >= len(symbols): raise ValueError("symbol offset out of range")
        nameend = symbols.find(b"\0", nameoff)
        if nameend < 0: raise ValueError("unterminated chained import symbol")
        out.append({"import_index": i, "symbol": symbols[nameoff:nameend].decode("utf-8", "strict"),
                    "library_ordinal": ordinal, "library": ordinal_name(ordinal, dylibs),
                    "weak_import": weak, "addend": addend, "imports_format": fmt})
    return out


# Mach-O load-command constants used by the read-only file walker.
_LC_SEGMENT_64 = 0x19
_LC_DYLD_INFO = {0x22, 0x80000022}
_LC_CHAINED_FIXUPS = 0x80000034
_DYLIB_COMMANDS = {
    0x0C: "strong", 0x80000018: "weak", 0x8000001F: "reexport",
    0x80000023: "upward", 0x20: "lazy",
}


def inspect_macho_bytes(raw):
    """Enumerate classic binds and chained import records from a thin arm64 image."""
    if len(raw) < 32:
        raise ValueError("Mach-O header truncated")
    magic, cpu, _, _, ncmds, command_bytes, _, _ = struct.unpack_from("<IiiIIIII", raw, 0)
    if magic != 0xFEEDFACF or cpu != 0x0100000C:
        raise ValueError("only thin little-endian arm64 Mach-O is supported")
    command_end = 32 + command_bytes
    if command_end > len(raw):
        raise ValueError("load-command region exceeds file")
    cursor, segments, dylibs = 32, [], []
    dyld_info, chained = None, None
    for _ in range(ncmds):
        if cursor + 8 > command_end:
            raise ValueError("truncated load command")
        cmd, size = struct.unpack_from("<II", raw, cursor)
        if size < 8 or cursor + size > command_end:
            raise ValueError("invalid load-command size")
        if cmd == _LC_SEGMENT_64:
            if size < 72: raise ValueError("truncated segment command")
            name = raw[cursor+8:cursor+24].split(b"\0", 1)[0].decode("ascii", "replace")
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", raw, cursor+24)
            segments.append({"name": name, "vmaddr": vmaddr, "vmsize": vmsize,
                             "fileoff": fileoff, "filesize": filesize})
        elif cmd in _DYLIB_COMMANDS:
            if size < 24: raise ValueError("truncated dylib command")
            nameoff = struct.unpack_from("<I", raw, cursor+8)[0]
            if nameoff >= size: raise ValueError("dylib name offset out of range")
            end = raw.find(b"\0", cursor+nameoff, cursor+size)
            if end < 0: raise ValueError("unterminated dylib name")
            dylibs.append({"name": raw[cursor+nameoff:end].decode("utf-8", "strict"),
                           "kind": _DYLIB_COMMANDS[cmd]})
        elif cmd in _LC_DYLD_INFO:
            if size < 48: raise ValueError("truncated dyld info command")
            dyld_info = struct.unpack_from("<8I", raw, cursor+8)
        elif cmd == _LC_CHAINED_FIXUPS:
            if size < 16: raise ValueError("truncated chained-fixups command")
            chained = struct.unpack_from("<II", raw, cursor+8)
        cursor += size
    if cursor != command_end:
        raise ValueError("load-command byte count mismatch")

    dylib_names = [item["name"] for item in dylibs]
    classic = []
    classic_bind_errors = []
    classic_bind_recovery = {}
    if dyld_info:
        _, _, bind_off, bind_size, weak_off, weak_size, lazy_off, lazy_size = dyld_info
        for label, offset, size in (("bind", bind_off, bind_size),
                                    ("weak_bind", weak_off, weak_size),
                                    ("lazy_bind", lazy_off, lazy_size)):
            if not size: continue
            if offset + size > len(raw):
                classic_bind_errors.append({
                    "stream_kind": label, "error": "stream out of file bounds"
                })
                continue
            stream_errors = []
            stream_recovery = {}
            try:
                classic.extend(decode_bind_stream(
                    raw[offset:offset+size], segments, dylib_names, label,
                    tolerate_invalid=True, errors_out=stream_errors,
                    recovery_out=stream_recovery
                ))
                classic_bind_errors.extend(stream_errors)
                classic_bind_recovery[label] = stream_recovery
            except ValueError as exc:
                classic_bind_errors.append({
                    "stream_kind": label, "stream_offset": None,
                    "opcode": None, "error": str(exc)
                })
    chained_rows = []
    chained_pointer_error = None
    chained_pointer_report = {
        "chain_pointer_count": 0, "bind_slot_count": 0, "bind_slots": [],
        "rebase_slot_count": 0, "rebase_slots": [],
        "supported_pointer_formats": [1, 2, 6, 9, 12],
        "unsupported_pointer_formats_fail_closed": True,
    }
    if chained:
        offset, size = chained
        chained_rows = decode_chained_imports(raw, offset, size, dylib_names)
        try:
            chained_pointer_report = walk_chained_pointer_slots(
                raw, offset, size, segments, dylib_names
            )
        except ValueError as exc:
            # Keep the independently decoded import table and classic binds
            # visible when one pointer format cannot be walked. Never guess
            # slot addresses for an unsupported or malformed chain format.
            chained_pointer_error = str(exc)

    # Produce one address-level inventory across classic binds, chained binds,
    # and chained rebases. Preserve original decoder records and normalize only
    # the file offset used for duplicate detection.
    fixup_slots = []
    for row in classic:
        slot = dict(row)
        slot["slot_source"] = "classic_dyld_bind"
        slot["slot_kind"] = "bind"
        fixup_slots.append(slot)
    for row in chained_pointer_report["bind_slots"]:
        slot = dict(row)
        slot["slot_source"] = "chained_fixups"
        slot["slot_kind"] = "bind"
        fixup_slots.append(slot)
    for row in chained_pointer_report["rebase_slots"]:
        slot = dict(row)
        slot["slot_source"] = "chained_fixups"
        slot["slot_kind"] = "rebase"
        fixup_slots.append(slot)

    offset_owners = {}
    for row in fixup_slots:
        raw_offset = row.get("file_offset")
        if raw_offset is None:
            continue
        normalized = int(raw_offset, 16) if isinstance(raw_offset, str) else raw_offset
        offset_owners.setdefault(normalized, []).append(row)
    duplicate_slots = [
        {"file_offset": hex(offset), "entries": len(rows),
         "sources": [row["slot_source"] for row in rows],
         "kinds": [row["slot_kind"] for row in rows]}
        for offset, rows in sorted(offset_owners.items()) if len(rows) > 1
    ]

    return {
        "architecture": "arm64",
        "dylibs_in_ordinal_order": dylibs,
        "classic_bind_count": len(classic),
        "classic_binds": classic,
        "classic_bind_errors": classic_bind_errors,
        "classic_bind_recovery": classic_bind_recovery,
        "chained_import_count": len(chained_rows),
        "chained_imports": chained_rows,
        "chained_pointer_count": chained_pointer_report["chain_pointer_count"],
        "chained_bind_slot_count": chained_pointer_report["bind_slot_count"],
        "chained_bind_slots": chained_pointer_report["bind_slots"],
        "chained_rebase_slot_count": chained_pointer_report["rebase_slot_count"],
        "chained_rebase_slots": chained_pointer_report["rebase_slots"],
        "chained_pointer_walk_error": chained_pointer_error,
        "fixup_slot_count": len(fixup_slots),
        "fixup_slots": fixup_slots,
        "duplicate_slot_count": len(duplicate_slots),
        "duplicate_slot_file_offsets": duplicate_slots,
        "fixup_formats_seen": [
            name for name, present in (("classic_dyld_bind", bool(dyld_info)),
                                       ("chained_fixups", bool(chained))) if present
        ],
        "mutated": False,
    }


def main():
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("macho", type=Path)
    parser.add_argument("--json", dest="json_path", type=Path)
    args = parser.parse_args()
    report = inspect_macho_bytes(args.macho.read_bytes())
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.json_path:
        args.json_path.write_text(rendered + "\\n", encoding="utf-8")
    print("Classic bind slots: {}; chained imports: {}; read-only".format(
        report["classic_bind_count"], report["chained_import_count"]))
    return 0



def walk_chained_pointer_slots(raw, dataoff, datasize, segments, dylibs):
    """Map supported PTR_64/PTR_64_OFFSET chains to concrete file/VM slots.

    ARM64e and other pointer formats fail closed until their bit layouts and
    authentication semantics are implemented and tested.
    """
    imports = decode_chained_imports(raw, dataoff, datasize, dylibs)
    end = dataoff + datasize
    header = struct.unpack_from("<7I", raw, dataoff)
    _, starts_off, _, _, _, _, _ = header
    starts_base = dataoff + starts_off
    if starts_base + 4 > end:
        raise ValueError("truncated starts-in-image header")
    segment_count = struct.unpack_from("<I", raw, starts_base)[0]
    offsets_base = starts_base + 4
    if segment_count > len(segments) or offsets_base + segment_count * 4 > end:
        raise ValueError("starts-in-image segment table is invalid")

    image_base = next((s["vmaddr"] for s in segments if s["name"] == "__TEXT"),
                      min((s["vmaddr"] for s in segments), default=0))
    bind_slots = []
    rebase_slots = []
    pointer_count = 0

    for seg_index in range(segment_count):
        info_rel = struct.unpack_from("<I", raw, offsets_base + seg_index * 4)[0]
        if info_rel == 0:
            continue
        info = starts_base + info_rel
        if info + 22 > end:
            raise ValueError("truncated starts-in-segment record")
        info_size, page_size, pointer_format, segment_offset, _, page_count = struct.unpack_from(
            "<IHHQIH", raw, info
        )
        if info_size < 22 or info + info_size > end or page_size == 0:
            raise ValueError("invalid starts-in-segment bounds")
        if pointer_format not in (1, 2, 6, 9, 12):
            raise ValueError(f"unsupported chained pointer format {pointer_format}")
        if page_count > (info_size - 22) // 2:
            raise ValueError("page-start array exceeds starts-in-segment record")
        page_starts = list(struct.unpack_from("<" + "H" * page_count, raw, info + 22))
        page_array_base = info + 22
        total_page_entries = (info_size - 22) // 2
        segment = segments[seg_index]
        segment_vm_start = image_base + segment_offset
        if segment_vm_start != segment["vmaddr"]:
            raise ValueError("chained segment offset does not match Mach-O segment VM address")

        for page_index, page_entry in enumerate(page_starts):
            if page_entry == 0xFFFF:
                continue
            if page_entry & 0x8000:
                overflow_index = page_entry & 0x7FFF
                if overflow_index < page_count or overflow_index >= total_page_entries:
                    raise ValueError("multi-start overflow index is out of range")
                starts = []
                for _ in range(total_page_entries - overflow_index):
                    value = struct.unpack_from("<H", raw, page_array_base + overflow_index * 2)[0]
                    overflow_index += 1
                    starts.append(value & 0x7FFF)
                    if value & 0x8000:
                        break
                else:
                    raise ValueError("unterminated multi-start overflow list")
            else:
                starts = [page_entry]

            for start in starts:
                if start >= page_size:
                    raise ValueError("chain start exceeds page size")
                vm = segment_vm_start + page_index * page_size + start
                page_vm_end = segment_vm_start + (page_index + 1) * page_size
                chain_vm = vm
                chain_steps = 0
                while True:
                    chain_steps += 1
                    pointer_count += 1
                    if chain_steps > page_size // 4 + 1:
                        raise ValueError("chained pointer loop or excessive chain length")
                    if chain_vm < vm or chain_vm + 8 > page_vm_end:
                        raise ValueError("chained pointer leaves its page")
                    if not (segment["vmaddr"] <= chain_vm and
                            chain_vm + 8 <= segment["vmaddr"] + segment["filesize"]):
                        raise ValueError("chained pointer is not file-backed by its segment")
                    file_offset = segment["fileoff"] + chain_vm - segment["vmaddr"]
                    if file_offset + 8 > len(raw):
                        raise ValueError("chained pointer exceeds file bounds")
                    word = struct.unpack_from("<Q", raw, file_offset)[0]
                    arm64e = pointer_format in (1, 9, 12)
                    auth_diversity = None
                    auth_addr_div = None
                    auth_key = None
                    if arm64e:
                        authenticated = bool((word >> 63) & 1)
                        is_bind = bool((word >> 62) & 1)
                        next_delta = (word >> 51) & 0x7FF
                        ordinal_bits = 24 if pointer_format == 12 else 16
                        import_index = word & ((1 << ordinal_bits) - 1)
                        if authenticated:
                            # ARM64e authenticated bind metadata is part of the
                            # pointer's signing contract; preserve it verbatim.
                            auth_diversity = (word >> 32) & 0xFFFF
                            auth_addr_div = bool((word >> 48) & 1)
                            auth_key = (word >> 49) & 0x3
                            pointer_addend = 0
                        else:
                            pointer_addend = signed((word >> 32) & 0x7FFFF, 19)
                    else:
                        authenticated = False
                        is_bind = bool(word >> 63)
                        next_delta = (word >> 51) & 0xFFF
                        import_index = word & 0xFFFFFF
                        pointer_addend = signed((word >> 24) & 0xFF, 8)
                    if is_bind:
                        if import_index >= len(imports):
                            raise ValueError("chained pointer import ordinal is out of range")
                        imported = imports[import_index]
                        bind_slots.append({
                            "segment_index": seg_index,
                            "segment": segment["name"],
                            "page_index": page_index,
                            "vm_address": hex(chain_vm),
                            "file_offset": hex(file_offset),
                            "import_index": import_index,
                            "symbol": imported["symbol"],
                            "library_ordinal": imported["library_ordinal"],
                            "library": imported["library"],
                            "weak_import": imported["weak_import"],
                            "import_addend": imported["addend"],
                            "pointer_addend": pointer_addend,
                            "combined_addend": imported["addend"] + pointer_addend,
                            "pointer_format": pointer_format,
                            "authenticated": authenticated,
                            "auth_diversity": auth_diversity,
                            "auth_addr_div": auth_addr_div,
                            "auth_key": auth_key,
                        })
                    else:
                        if arm64e:
                            if authenticated:
                                target_value = word & 0xFFFFFFFF
                                target_kind = "image_vm_offset"
                            else:
                                target_value = (word & ((1 << 43) - 1)) | (((word >> 43) & 0xFF) << 56)
                                target_kind = "preferred_vm_address" if pointer_format == 1 else "image_vm_offset"
                            rebase_slots.append({
                                "segment_index": seg_index,
                                "segment": segment["name"],
                                "page_index": page_index,
                                "vm_address": hex(chain_vm),
                                "file_offset": hex(file_offset),
                                "pointer_format": pointer_format,
                                "authenticated": authenticated,
                                "target_value": hex(target_value),
                                "target_kind": target_kind,
                                "auth_diversity": auth_diversity,
                                "auth_addr_div": auth_addr_div,
                                "auth_key": auth_key,
                            })
                        else:
                            target_value = word & ((1 << 36) - 1)
                            high8 = (word >> 36) & 0xFF
                            if pointer_format == 2:
                                target_value |= high8 << 56
                                target_kind = "preferred_vm_address"
                            else:
                                target_kind = "image_vm_offset"
                            rebase_slots.append({
                                "segment_index": seg_index,
                                "segment": segment["name"],
                                "page_index": page_index,
                                "vm_address": hex(chain_vm),
                                "file_offset": hex(file_offset),
                                "pointer_format": pointer_format,
                                "authenticated": False,
                                "target_value": hex(target_value),
                                "target_kind": target_kind,
                                "high8": high8,
                            })
                    if next_delta == 0:
                        break
                    chain_vm += next_delta * (8 if arm64e else 4)

    return {
        "chain_pointer_count": pointer_count,
        "bind_slot_count": len(bind_slots),
        "bind_slots": bind_slots,
        "rebase_slot_count": len(rebase_slots),
        "rebase_slots": rebase_slots,
        "supported_pointer_formats": [1, 2, 6, 9, 12],
        "unsupported_pointer_formats_fail_closed": True,
    }


if __name__ == "__main__":
    raise SystemExit(main())
