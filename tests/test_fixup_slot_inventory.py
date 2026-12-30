import unittest

from scripts.build_fixup_slot_inventory import build_inventory


class FixupSlotInventoryTests(unittest.TestCase):
    def setUp(self):
        self.policy = {
            "baseline": {"bundle_id": "com.openai.chat", "targets": ["ios15", "ios16_2"]},
            "dependencies": [{
                "provider": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit",
                "disposition": {
                    "ios15": "blocked",
                    "ios16_2": "blocked",
                },
                "implementation_status": "unresolved",
                "symbol_dispositions": {
                    "_$sFinanceKitExample": {
                        "kind": "swift_enum_case",
                        "ios15": "blocked_no_framework",
                        "ios16_2": "blocked_no_framework",
                        "abi_review": "required",
                        "implementation_status": "unresolved",
                    }
                },
            }],
        }
        self.audit = {
            "binary_mutated": False,
            "errors": [],
            "unsupported_images": [],
            "summary": {
                "ipa_sha256": "abc",
                "macho_images_parsed": 1,
                "all_fixup_slots": 2,
                "classic_bind_stream_errors": 0,
            },
            "images": [{
                "path": "Payload/ChatGPT.app/ChatGPT",
                "slice": "thin",
                "fixup_slots": [
                    {
                        "library": "/System/Library/Frameworks/FinanceKit.framework/FinanceKit",
                        "symbol": "_$sFinanceKitExample",
                        "slot_source": "chained_fixups",
                        "slot_kind": "bind",
                        "file_offset": "0x200",
                        "vm_address": "0x100000200",
                        "library_ordinal": 3,
                        "weak_import": False,
                        "addend": 0,
                        "pointer_format": 2,
                        "authenticated": False,
                    },
                    {
                        "library": "/System/Other.framework/Other",
                        "symbol": "_ignored",
                        "slot_source": "classic_dyld_bind",
                        "slot_kind": "bind",
                        "file_offset": "0x208",
                    },
                ],
            }],
        }

    def test_exact_provider_symbol_join_retains_slot_metadata_and_never_authorizes_stub(self):
        result = build_inventory(self.audit, self.policy, "ios15")
        self.assertEqual(result["summary"]["matched_symbol_count"], 1)
        self.assertEqual(result["summary"]["matched_fixup_slot_count"], 1)
        row = result["symbols"][0]
        self.assertEqual(row["mangled_name"], "_$sFinanceKitExample")
        self.assertEqual(row["symbol_kind"], "swift_enum_case")
        self.assertEqual(row["slots"][0]["file_offset"], "0x200")
        self.assertEqual(row["slots"][0]["pointer_format"], 2)
        self.assertFalse(row["safe_to_stub"])
        self.assertEqual(result["summary"]["redirect_candidates"], 0)
        self.assertEqual(result["summary"]["stubs_authorized"], 0)

    def test_incomplete_audit_is_rejected(self):
        self.audit["errors"] = [{"path": "bad", "error": "parse failed"}]
        with self.assertRaisesRegex(ValueError, "parse errors"):
            build_inventory(self.audit, self.policy, "ios15")

    def test_duplicate_slot_identity_is_rejected(self):
        first = self.audit["images"][0]["fixup_slots"][0]
        self.audit["images"][0]["fixup_slots"].append(dict(first))
        with self.assertRaisesRegex(ValueError, "duplicate fixup slot"):
            build_inventory(self.audit, self.policy, "ios15")


if __name__ == "__main__":
    unittest.main()
