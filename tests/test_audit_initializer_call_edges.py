import unittest

from scripts.audit_initializer_call_edges import parse_call_sites


class InitializerCallEdgeTests(unittest.TestCase):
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

    def test_ignores_non_call_instructions(self):
        result = parse_call_sites("1000: d503201f nop\n1004: 14000001 b 0x1008")
        self.assertEqual(result["direct_bl_count"], 0)
        self.assertEqual(result["indirect_blr_count"], 0)


if __name__ == "__main__":
    unittest.main()
