import unittest

from scripts.audit_encore_initializer_code import summarize


class EncoreInitializerSummaryTests(unittest.TestCase):
    def test_summary_separates_resolved_and_runtime_claims(self):
        row = summarize(
            "EncoreApps16",
            {
                "initializer_count": 2,
                "status_counts": {"resolved-text": 1, "unresolved": 1},
                "initializers": [
                    {"status": "resolved-text", "target": "0x1000"},
                    {"status": "unresolved"},
                ],
            },
            [{"instruction_count": 4}, {"instruction_count": 0}],
            {"traces": [{"direct_bl_count": 1, "indirect_blr_count": 2}]},
        )
        self.assertEqual(row["resolved_text_initializer_count"], 1)
        self.assertEqual(row["disassembled_initializer_count"], 1)
        self.assertIn("no proof", row["scope"])


if __name__ == "__main__":
    unittest.main()
