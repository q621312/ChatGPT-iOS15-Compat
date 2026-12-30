"""Fail-closed, read-only decoders for Mach-O dyld import metadata."""
from __future__ import annotations
import struct
import zlib


def uleb(data, pos):
    value = shift = 0
    while pos < len(data):
        b = data[pos]; pos += 1
        value |= (b & 0x7f) << shift
        if not b & 0x80:
            return value, pos
        shift += 7
        if shift > 63: break
    raise ValueError("invalid ULEB128")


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


def decode_bind_stream(data, segments, dylibs, stream_kind="bind", pointer_size=8):
    """Decode classic dyld bind opcodes; threaded binds are explicitly unsupported."""
    if pointer_size not in (4, 8): raise ValueError("invalid pointer size")
    ordinal, symbol, flags, bind_type, addend = 0, None, 0, 1, 0
    seg_index, seg_offset = None, 0
    out, pos, steps = [], 0, 0

    def emit():
        if symbol is None or seg_index is None or seg_index >= len(segments):
            raise ValueError("bind uses unset symbol or segment")
        seg = segments[seg_index]
        if seg_offset + pointer_size > seg["vmsize"]:
            raise ValueError("bind exceeds segment")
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

    while pos < len(data):
        steps += 1
        if steps > max(1000000, len(data) * 32): raise ValueError("opcode limit exceeded")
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
            seg_index = imm
            seg_offset, pos = uleb(data, pos)
            if seg_index >= len(segments): raise ValueError("segment index out of range")
        elif op == 0x80:
            delta, pos = uleb(data, pos); seg_offset += delta
        elif op == 0x90:
            emit(); seg_offset += pointer_size
        elif op == 0xa0:
            emit(); delta, pos = uleb(data, pos); seg_offset += pointer_size + delta
        elif op == 0xb0:
            emit(); seg_offset += pointer_size + imm * pointer_size
        elif op == 0xc0:
            count, pos = uleb(data, pos); skip, pos = uleb(data, pos)
            if count > 100000: raise ValueError("repeat count too large")
            for _ in range(count):
                emit(); seg_offset += pointer_size + skip
        elif op == 0xd0:
            raise ValueError("threaded bind opcode unsupported")
        else: raise ValueError(f"unknown bind opcode {op:#x}")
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
