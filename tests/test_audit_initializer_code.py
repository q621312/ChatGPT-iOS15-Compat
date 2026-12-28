import unittest

from scripts.audit_initializer_code import parse_disassembly_output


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

    def test_accepts_short_arm64_vm_addresses(self):
        output = """## 0x14000 (function=0x14000, size=8)\n0000000000014000: 00 00 00 94 bl 0x49af0\n0000000000014004: c0 03 5f d6 ret\n"""
        rows = parse_disassembly_output(output, ["0x14000"])
        self.assertEqual(rows[0]["instruction_count"], 2)
        self.assertEqual(rows[0]["direct_call_targets"], ["0x49af0"])

    def test_marks_missing_disassembly_as_unresolved(self):
        rows = parse_disassembly_output("## 0x2000: no containing function", ["0x2000"])
        self.assertEqual(rows[0]["resolution"], "unresolved")


if __name__ == "__main__":
    unittest.main()
