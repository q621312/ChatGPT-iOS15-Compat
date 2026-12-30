import unittest

from scripts.build_provider_callsite_summary import build_summary


class ProviderCallsiteSummaryTests(unittest.TestCase):
    def test_joins_exact_symbols_and_images(self):
        matrix = {
            "schema_version": 1,
            "targets": {
                "ios15": {
                    "provider_slot_count": 3,
                    "provider_symbol_count": 2,
                    "symbols": [
                        {
                            "mangled_name": "_$sAppIntents.foo",
                            "symbol_kind": "swift_function",
                            "policy_disposition": "review",
                            "slot_count": 2,
                            "strong_import_count": 2,
                            "weak_import_count": 0,
                            "slots": [
                                {"image_path": "Payload/App"},
                                {"image_path": "Payload/Widget"},
                            ],
                        },
                        {
                            "mangled_name": "_$sAppIntents.BarMp",
                            "symbol_kind": "protocol_descriptor",
                            "policy_disposition": "never_stub",
                            "slot_count": 1,
                            "strong_import_count": 1,
                            "weak_import_count": 0,
                            "slots": [{"image_path": "Payload/App"}],
                        },
                    ],
                },
            },
        }
        calls = {
            "schema_version": 2,
            "images_scanned": 2,
            "direct_bl_call_count": 7,
            "images": [
                {
                    "image_path": "Payload/App",
                    "symbol_call_counts": {"_$sAppIntents.foo": 3},
                    "symbol_stub_counts": {"_$sAppIntents.foo": 1},
                },
                {
                    "image_path": "Payload/Widget",
                    "symbol_call_counts": {"_$sAppIntents.foo": 2},
                    "symbol_stub_counts": {"_$sAppIntents.foo": 1},
                },
            ],
        }

        report = build_summary(matrix, calls)
        target = report["targets"]["ios15"]
        self.assertEqual(target["direct_bl_call_count"], 5)
        self.assertEqual(target["symbols_with_direct_bl_calls"], 1)
        self.assertEqual(target["symbols"][0]["mangled_name"], "_$sAppIntents.foo")
        self.assertEqual(target["symbols"][0]["direct_bl_call_count"], 5)
        self.assertEqual(target["symbols"][0]["symbol_stub_count"], 2)
        descriptor = next(x for x in target["symbols"] if x["mangled_name"].endswith("BarMp"))
        self.assertEqual(descriptor["direct_bl_call_count"], 0)
        self.assertEqual(report["safety"]["redirects_authorized"], 0)

    def test_zero_direct_calls_does_not_claim_unused(self):
        report = build_summary(
            {"targets": {"ios16_2": {"symbols": []}}},
            {"images": [], "images_scanned": 0, "direct_bl_call_count": 0},
        )
        self.assertTrue(report["safety"]["zero_direct_bl_count_does_not_mean_unused"])
        self.assertFalse(report["runtime_reachability_inferred"])


if __name__ == "__main__":
    unittest.main()
