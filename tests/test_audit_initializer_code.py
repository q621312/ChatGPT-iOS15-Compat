import unittest

from scripts.audit_initializer_code import parse_disassembly_output, parse_macho_symbols, resolve_call_target


class InitializerDisassemblyTests(unittest.TestCase):
    def test_parses_function_calls_and_indirect_branches(self):
        output = """## 0x1000 (function=0x1000, size=16)
0000000000001000: 00 00 00 94 bl 0x2000
0000000000001004: 00 00 3f d6 blr x8
0000000000001008: 20 01 1f d6 br x9
000000000000100c: c0 03 5f d6 ret
"""
        rows = parse_disassembly_output(output, ["0x1000"])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["resolution"], "function")
        self.assertEqual(row["function_start"], "0x1000")
        self.assertEqual(row["instruction_count"], 4)
        self.assertEqual(row["bl_count"], 1)
        self.assertEqual(row["blr_count"], 1)
        self.assertEqual(row["br_count"], 1)
        self.assertEqual(row["direct_call_targets"], ["0x2000"])
        sites = row["indirect_branch_sites"]
        self.assertEqual([(x["instruction_address"], x["mnemonic"], x["operand"]) for x in sites], [
            ("0x0000000000001004", "blr", "x8"),
            ("0x0000000000001008", "br", "x9"),
        ])
        self.assertEqual(sites[0]["context_before"][-1]["address"], "0x0000000000001000")
        self.assertEqual(sites[0]["context_after"][0]["address"], "0x0000000000001008")
        self.assertEqual(sites[1]["context_before"][-1]["address"], "0x0000000000001004")
        self.assertEqual(sites[1]["context_after"][0]["address"], "0x000000000000100c")

    def test_accepts_short_arm64_vm_addresses(self):
        output = """## 0x14000 (function=0x14000, size=8)\n14000: 00 00 00 94 bl 0x49af0\n14004: c0 03 5f d6 ret\n"""
        rows = parse_disassembly_output(output, ["0x14000"])
        self.assertEqual(rows[0]["instruction_count"], 2)
        self.assertEqual(rows[0]["direct_call_targets"], ["0x49af0"])


    def test_resolves_symbol_and_section_for_direct_target(self):
        header = bytearray(32)
        import struct
        struct.pack_into("<Ii", header, 0, 0xFEEDFACF, 0x0100000C)
        struct.pack_into("<I", header, 16, 2)
        segment = struct.pack("<II16sQQQQiiII", 0x19, 152, b"__TEXT\0" + b"\0"*9,
                              0x1000, 0x1000, 0, 0x1000, 7, 5, 1, 0)
        section = struct.pack("<16s16sQQIIIIIIII", b"__text\0"+b"\0"*9,
                              b"__TEXT\0"+b"\0"*9, 0x1000, 0x1000, 0, 2, 0, 0, 0, 0, 0, 0)
        symtab_cmd = struct.pack("<IIIIII", 0x2, 24, 32+152+24, 1, 32+152+24+16, 6)
        nlist = struct.pack("<IBBHQ", 1, 0x0F, 1, 0, 0x1200)
        strings = b"\0_foo\0"
        raw = bytes(header) + segment + section + symtab_cmd + nlist + strings
        sections, symbols, names, indirect_symbols = parse_macho_symbols(raw)
        resolved = resolve_call_target("0x1204", sections, symbols, names, indirect_symbols)
        self.assertEqual(resolved["section"], "__TEXT,__text")
        self.assertEqual(resolved["nearest_symbol"], "_foo")
        self.assertEqual(resolved["offset_from_nearest_symbol"], 4)


    def test_resolves_stub_to_indirect_import_symbol(self):
        import struct
        header=bytearray(32)
        struct.pack_into("<Ii",header,0,0xFEEDFACF,0x0100000C)
        struct.pack_into("<I",header,16,3)
        segment=struct.pack("<II16sQQQQiiII",0x19,152,b"__TEXT\0"+b"\0"*9,
            0x1000,0x1000,0,0x1000,7,5,1,0)
        section=struct.pack("<16s16sQQIIIIIIII",b"__stubs\0"+b"\0"*8,
            b"__TEXT\0"+b"\0"*9,0x1000,12,0,2,0,0,0x8,0,12,0)
        symoff=32+152+24+80
        stroff=symoff+16
        indoff=stroff+15
        symtab=struct.pack("<IIIIII",0x2,24,symoff,1,stroff,15)
        dysym=struct.pack("<20I",0xB,80,*([0]*12),indoff,1,0,0,0,0)
        nlist=struct.pack("<IBBHQ",1,0x01,0,0,0)
        strings=b"\0_objc_release\0"
        indirect=struct.pack("<I",0)
        raw=bytes(header)+segment+section+symtab+dysym+nlist+strings+indirect
        sections,symbols,names,indirect_symbols=parse_macho_symbols(raw)
        resolved=resolve_call_target("0x1004",sections,symbols,names,indirect_symbols)
        self.assertEqual(resolved["section"],"__TEXT,__stubs")
        self.assertEqual(resolved["stub_import_symbol"],"_objc_release")


    def test_finds_global_slot_feeding_indirect_branch(self):
        from scripts.audit_initializer_code import find_global_pointer_slot
        site = {
            "operand": "x16",
            "context_before": [
                {"address": "0x1000", "text": "50 c7 01 d0 adrp x16, 14570 ; 0xd3ba000"},
                {"address": "0x1004", "text": "10 6e 43 f9 ldr x16, [x16, #0x6d8]"},
            ],
        }
        self.assertEqual(find_global_pointer_slot(site), 0xD3BA6D8)


    def test_does_not_match_stale_adrp_after_register_is_reloaded(self):
        from scripts.audit_initializer_code import find_global_pointer_slot
        site = {
            "operand": "x8",
            "context_before": [
                {"address": "0x1000", "text": "08 00 00 90 adrp x8, 0 ; 0xd72000"},
                {"address": "0x1004", "text": "08 01 40 f9 ldr x8, [x8]"},
                {"address": "0x1008", "text": "e8 07 40 f9 ldr x8, [sp, #0x8]"},
                {"address": "0x100c", "text": "08 01 40 f9 ldr x8, [x8]"},
            ],
        }
        self.assertIsNone(find_global_pointer_slot(site))


    def test_finds_global_slot_in_llvm_tab_separated_disassembly(self):
        from scripts.audit_initializer_code import find_global_pointer_slot
        site = {
            "operand": "x16",
            "context_before": [
                {"address": "0x1000", "text": "50 c7 01 d0\tadrp\tx16, 14570 ; 0xd3ba000"},
                {"address": "0x1004", "text": "10 6e 43 f9\tldr\tx16, [x16, #0x6d8]"},
            ],
        }
        self.assertEqual(find_global_pointer_slot(site), 0xD3BA6D8)

    def test_marks_missing_disassembly_as_unresolved(self):
        rows = parse_disassembly_output("## 0x2000: no containing function", ["0x2000"])
        self.assertEqual(rows[0]["resolution"], "unresolved")


if __name__ == "__main__":
    unittest.main()
