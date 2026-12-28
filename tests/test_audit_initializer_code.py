import unittest

from scripts.audit_initializer_code import parse_disassembly_output


class InitializerDisassemblyTests(unittest.TestCase):
    def test_parses_function_calls_and_indirect_branches(self):
        output = """## 0x1000 (function=0x1000, size=16)
0000000000001000: bl 0x2000
0000000000001004: blr x8
0000000000001008: br x9
000000000000100c: ret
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

    def test_marks_missing_disassembly_as_unresolved(self):
        rows = parse_disassembly_output("## 0x2000: no containing function", ["0x2000"])
        self.assertEqual(rows[0]["resolution"], "unresolved")


if __name__ == "__main__":
    unittest.main()
