#!/usr/bin/env python3
"""Read-only ARM64 direct-call cross-reference scanner for Mach-O symbol stubs.

This deliberately reports only statically decoded BL instructions whose immediate
branch target exactly matches a symbol-stub entry. It does not infer runtime
reachability, indirect calls, Swift dispatch, or feature execution.
"""
from __future__ import annotations
import argparse
import json
from collections import Counter
import struct
import zipfile
from pathlib import PurePosixPath

MH_MAGIC_64 = 0xFEEDFACF
CPU_TYPE_ARM64 = 0x0100000C
LC_SEGMENT_64 = 0x19
LC_SYMTAB = 0x2
LC_DYSYMTAB = 0xB
SECTION_TYPE = 0xFF
S_SYMBOL_STUBS = 0x8
INDIRECT_SYMBOL_LOCAL = 0x80000000
INDIRECT_SYMBOL_ABS = 0x40000000


def decode_bl_target(word: int, pc: int):
    """Return target of ARM64 BL imm26, or None for every other instruction."""
    if word & 0xFC000000 != 0x94000000:
        return None
    imm26 = word & 0x03FFFFFF
    if imm26 & 0x02000000:
        imm26 -= 0x04000000
    return (pc + (imm26 << 2)) & 0xFFFFFFFFFFFFFFFF


def parse_macho(raw: bytes, image_path: str, summary_only: bool = False):
    if len(raw) < 32:
        raise ValueError("truncated Mach-O header")
    magic, cpu, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from("<IiiIIIII", raw)
    if magic != MH_MAGIC_64 or cpu != CPU_TYPE_ARM64:
        raise ValueError("expected thin little-endian ARM64 Mach-O")
    cmd_end = 32 + sizeofcmds
    if cmd_end > len(raw):
        raise ValueError("load commands exceed file bounds")
    sections, symtab, dysymtab = [], None, None
    pos = 32
    for _ in range(ncmds):
        if pos + 8 > cmd_end:
            raise ValueError("truncated load command")
        cmd, size = struct.unpack_from("<II", raw, pos)
        if size < 8 or pos + size > cmd_end:
            raise ValueError("invalid load command size")
        if cmd == LC_SEGMENT_64:
            if size < 72:
                raise ValueError("truncated segment command")
            nsects = struct.unpack_from("<I", raw, pos + 64)[0]
            if 72 + nsects * 80 > size:
                raise ValueError("section table exceeds segment command")
            for i in range(nsects):
                p = pos + 72 + i * 80
                sectname = raw[p:p+16].split(b"\0",1)[0].decode("ascii","replace")
                segname = raw[p+16:p+32].split(b"\0",1)[0].decode("ascii","replace")
                addr, length, offset, align, reloff, nreloc, flags, reserved1, reserved2, reserved3 = struct.unpack_from("<QQIIIIIIII", raw, p+32)
                sections.append({"name":sectname,"segment":segname,"addr":addr,"size":length,
                    "offset":offset,"flags":flags,"reserved1":reserved1,"reserved2":reserved2})
        elif cmd == LC_SYMTAB:
            if size < 24: raise ValueError("truncated LC_SYMTAB")
            symtab = struct.unpack_from("<IIII", raw, pos+8)
        elif cmd == LC_DYSYMTAB:
            if size < 80: raise ValueError("truncated LC_DYSYMTAB")
            dysymtab = struct.unpack_from("<18I", raw, pos+8)
        pos += size
    if pos != cmd_end:
        raise ValueError("load-command byte count mismatch")
    if not symtab or not dysymtab:
        return {"image_path":image_path,"stub_count":0,"direct_bl_call_count":0,"matches":[],
                "symbol_stub_counts":{},"symbol_call_counts":{},"summary_only":summary_only,
                "status":"missing_symbol_tables"}
    symoff,nsyms,stroff,strsize = symtab
    if symoff + nsyms*16 > len(raw) or stroff + strsize > len(raw):
        raise ValueError("symbol/string table exceeds file")
    strings = raw[stroff:stroff+strsize]
    symbols=[]
    for i in range(nsyms):
        strx, typ, sect, desc, value = struct.unpack_from("<IbbHQ", raw, symoff+i*16)
        if strx >= len(strings):
            symbols.append(None); continue
        end = strings.find(b"\0",strx)
        if end < 0: symbols.append(None); continue
        symbols.append(strings[strx:end].decode("utf-8","replace"))
    indirectoff, nindirect = dysymtab[12], dysymtab[13]
    if indirectoff + nindirect*4 > len(raw):
        raise ValueError("indirect symbol table exceeds file")
    indirect = struct.unpack_from("<"+"I"*nindirect, raw, indirectoff) if nindirect else ()
    stubs=[]
    for sec in sections:
        if sec["flags"] & SECTION_TYPE != S_SYMBOL_STUBS:
            continue
        stride=sec["reserved2"]
        if not stride or sec["size"] % stride:
            continue
        count=sec["size"]//stride
        first=sec["reserved1"]
        if first+count > len(indirect):
            raise ValueError("stub section indirect-symbol range exceeds table")
        for j in range(count):
            index=indirect[first+j]
            if index & (INDIRECT_SYMBOL_LOCAL|INDIRECT_SYMBOL_ABS):
                continue
            if index >= len(symbols) or not symbols[index]:
                continue
            stubs.append({"address":sec["addr"]+j*stride,"symbol":symbols[index],
                          "section":sec["name"],"file_offset":sec["offset"]+j*stride})
    stub_by_addr={x["address"]:x for x in stubs}
    stub_counts=Counter(x["symbol"] for x in stubs)
    matches=[]
    call_counts=Counter()
    bl_count=0
    for sec in sections:
        # Only executable instruction sections; S_ATTR_PURE_INSTRUCTIONS or SOME_INSTRUCTIONS.
        if not (sec["flags"] & 0x80000000 or sec["flags"] & 0x00000400):
            continue
        if sec["offset"] + sec["size"] > len(raw) or sec["size"] % 4:
            continue
        for off in range(0,sec["size"],4):
            word=struct.unpack_from("<I",raw,sec["offset"]+off)[0]
            target=decode_bl_target(word,sec["addr"]+off)
            if target is None: continue
            bl_count += 1
            stub=stub_by_addr.get(target)
            if stub:
                call_counts[stub["symbol"]] += 1
                if not summary_only:
                    matches.append({"caller_address":sec["addr"]+off,"caller_file_offset":sec["offset"]+off,
                        "target_stub_address":target,"symbol":stub["symbol"],"section":sec["name"]})
    return {"image_path":image_path,"stub_count":len(stubs),"direct_bl_instruction_count":bl_count,
            "direct_bl_call_count":sum(call_counts.values()),"matches":matches,
            "symbol_stub_counts":dict(sorted(stub_counts.items())),
            "symbol_call_counts":dict(sorted(call_counts.items())),"summary_only":summary_only,
            "status":"scanned_direct_bl_to_symbol_stubs"}


def scan_ipa(path: str, summary_only: bool = False):
    rows=[]
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            if info.is_dir() or not info.filename.startswith("Payload/"):
                continue
            with z.open(info) as f:
                head=f.read(4)
                if head != b"\xcf\xfa\xed\xfe":
                    continue
                raw=head+f.read()
            try:
                row=parse_macho(raw,info.filename,summary_only=summary_only)
                if row["status"] != "missing_symbol_tables":
                    rows.append(row)
            except ValueError as exc:
                rows.append({"image_path":info.filename,"status":"parse_error","error":str(exc)})
    return {"schema_version":2,"scope":"read-only direct ARM64 BL-to-symbol-stub cross references",
        "images_scanned":len(rows),"direct_bl_call_count":sum(x.get("direct_bl_call_count",0) for x in rows),
        "summary_only":summary_only,
        "matches":[] if summary_only else [{"image_path":x["image_path"],**m} for x in rows for m in x.get("matches",[])],
        "images":rows,"binary_mutated":False,"runtime_reachability_inferred":False,
        "coverage_limitations":["BLR/BR indirect calls are not resolved","ADRP/LDR/BR stub dispatch is not resolved",
        "Swift metadata/witness dispatch is not resolved","a static callsite does not prove runtime execution"]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ipa",required=True); p.add_argument("--output",required=True)
    p.add_argument("--summary-only",action="store_true",
                   help="store per-image/per-symbol call counts instead of every callsite")
    a=p.parse_args(); report=scan_ipa(a.ipa,summary_only=a.summary_only)
    with open(a.output,"w",encoding="utf-8") as f: json.dump(report,f,indent=2,sort_keys=True); f.write("\n")
    print(json.dumps({k:v for k,v in report.items() if k not in ("matches","images")},indent=2))
if __name__=="__main__":
    main()
