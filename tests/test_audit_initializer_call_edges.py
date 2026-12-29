import unittest
import struct

from scripts.audit_initializer_call_edges import (
    parse_call_sites, classify_indirect_call_origins, parse_symbol_names, parse_macho_sections, parse_stub_symbol_map, classify_direct_call_targets, summarize_image_traces, summarize_report,
)


class InitializerCallEdgeTests(unittest.TestCase):
    def test_parses_defined_symbols_from_macho_nlist(self):
        header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 1, 24, 0, 0)
        symtab = struct.pack("<IIIIII", 0x2, 24, 56, 1, 72, 8)
        nlist = struct.pack("<IBBHQ", 1, 0x0F, 1, 0, 0x1000)
        raw = header + symtab + nlist + bytes([0]) + b"_entry" + bytes([0])
        self.assertEqual(parse_symbol_names(raw), {0x1000: "_entry"})

    def test_separates_direct_and_indirect_calls(self):
        output = """
100000100: 94000004 bl 0x100000110
100000104: d63f0100 blr x8
100000108: 14000002 b 0x100000110
"""
        result = parse_call_sites(output)
        self.assertEqual(result["direct_bl_count"], 1)
        self.assertEqual(result["direct_bl"][0]["target"], "0x100000110")
        self.assertEqual(result["indirect_blr_count"], 1)
        self.assertEqual(result["indirect_blr"][0]["operand"], "x8")
        self.assertEqual(result["indirect_blr"][0]["context_before"][-1]["address"], "0x100000100")
        self.assertEqual(result["indirect_blr"][0]["context_before"][-1]["assembly"], "bl 0x100000110")

    def test_blr_context_retains_full_24_instruction_window(self):
        lines = [f"{0x2000 + index * 4:x}: d503201f nop" for index in range(30)]
        lines.append("2078: d63f0100 blr x8")
        result = parse_call_sites("\\n".join(lines))
        context = result["indirect_blr"][0]["context_before"]
        self.assertEqual(len(context), 24)
        self.assertEqual(context[0]["address"], "0x2018")
        self.assertEqual(context[-1]["address"], "0x2074")

    def test_classifies_bounded_blr_target_origin_without_claiming_resolution(self):
        calls = [
            {"operand": "x8", "context_before": [
                {"address": "0x1000", "assembly": "bl 0x2000"},
                {"address": "0x1004", "assembly": "e8 07 40 f9\tldr\tx8, [sp, #0x8]"},
            ]},
            {"operand": "x9", "context_before": [
                {"address": "0x1010", "assembly": "e9 02 40 f9\tldr\tx9, [x19]"},
            ]},
            {"operand": "x10", "context_before": [
                {"address": "0x1020", "assembly": "mov x10, x0"},
            ]},
        ]
        result = classify_indirect_call_origins(calls)
        self.assertEqual(result[0]["target_origin_classification"], "stack_slot_load")
        self.assertEqual(result[0]["target_origin_base_register"], "sp")
        self.assertEqual(result[0]["target_register_definitions"][0]["address"], "0x1004")
        self.assertEqual(result[1]["target_origin_classification"], "object_or_global_memory_load")
        self.assertEqual(result[1]["target_origin_base_register"], "x19")
        self.assertEqual(result[2]["target_origin_classification"], "register_copy_or_alias")
        self.assertNotIn("target", result[0])

    def test_classifies_direct_targets_using_exact_symbol_and_function_map(self):
        calls = [
            {"target": "0x1000"},
            {"target": "0x1008"},
            {"target": "0x1010"},
            {"operand": "x9"},
        ]
        result = classify_direct_call_targets(
            calls, [0x1000, 0x1010], {0x1000: "_entry", 0x1008: "_thunk"}
        )
        self.assertEqual(result[0]["target_classification"], "exact_symbol")
        self.assertEqual(result[0]["target_function_symbol"], "_entry")
        self.assertEqual(result[1]["target_classification"], "exact_symbol")
        self.assertEqual(result[1]["target_offset"], 8)
        self.assertEqual(result[2]["target_classification"], "function_start")
        self.assertEqual(result[3]["target_classification"], "unresolved_operand")

    def test_maps_direct_call_into_symbol_stub_section(self):
        section = {"segment": "__TEXT", "name": "__stubs", "address": 0x2000,
                   "size": 0x30, "flags": 0x8, "reserved1": 12, "reserved2": 12}
        result = classify_direct_call_targets([{"target": "0x2018"}], [0x1000], {}, [section])
        self.assertEqual(result[0]["target_classification"], "symbol_stub_section")
        self.assertEqual(result[0]["stub_index"], 14)
        self.assertEqual(result[0]["stub_size"], 12)

    def test_resolves_stub_symbol_through_indirect_symbol_table(self):
        header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 3, 256, 0, 0)
        segname = b"__TEXT" + bytes(10)
        sectname = b"__stubs" + bytes(9)
        segment = struct.pack("<II16sQQQQiiII", 0x19, 152, segname, 0x2000, 12, 0, 0, 7, 5, 1, 0)
        section = struct.pack("<16s16sQQIIIIIIII", sectname, segname, 0x2000, 12, 0, 2, 0, 0, 0x8, 0, 12, 0)
        symtab_cmd = struct.pack("<IIIIII", 0x2, 24, 288, 1, 308, 14)
        dysym_values = [0] * 18
        dysym_values[12] = 304
        dysym_values[13] = 1
        dysym_cmd = struct.pack("<II18I", 0xB, 80, *dysym_values)
        nlist = struct.pack("<IBBHQ", 1, 0x01, 0, 0, 0)
        raw = header + segment + section + symtab_cmd + dysym_cmd + nlist + struct.pack("<I", 0) + bytes([0]) + b"_stub_target" + bytes([0])
        sections = parse_macho_sections(raw)
        self.assertEqual(parse_stub_symbol_map(raw, sections), {0x2000: "_stub_target"})

    def test_ignores_non_call_instructions(self):
        result = parse_call_sites("""1000: d503201f nop
1004: 14000001 b 0x1008""")
        self.assertEqual(result["direct_bl_count"], 0)
        self.assertEqual(result["indirect_blr_count"], 0)

    def test_summarizes_initializer_coverage_and_call_edges(self):
        report = {
            "image": "core",
            "initializer_count": 2,
            "traces": [
                {"status": "disassembled", "direct_bl_count": 3,
                 "indirect_blr_count": 1},
                {"status": "disassembly_failed"},
            ],
        }
        self.assertEqual(summarize_image_traces(report), {
            "initializer_count": 2,
            "disassembled_initializer_count": 1,
            "unresolved_initializer_count": 1,
            "direct_bl_count": 3,
            "indirect_blr_count": 1,
        })

    def test_aggregates_images_without_counting_unresolved_calls(self):
        images = [
            {"image": "core", "initializer_count": 1, "traces": [
                {"status": "disassembled", "direct_bl_count": 2,
                 "indirect_blr_count": 1}]},
            {"image": "platform", "initializer_count": 1, "traces": [
                {"status": "no_function_start"}]},
        ]
        totals = summarize_report(images)["summary"]["totals"]
        self.assertEqual(totals, {
            "initializer_count": 2,
            "disassembled_initializer_count": 1,
            "unresolved_initializer_count": 1,
            "direct_bl_count": 2,
            "indirect_blr_count": 1,
        })


if __name__ == "__main__":
    unittest.main()
