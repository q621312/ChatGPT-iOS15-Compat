import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from build_compat_import_inventory import build_inventory, validate_xrefs


def xrefs(hits):
    return {
        "reference_count": len(hits),
        "referenced_slot_count": len({h["slot_vm_address"] for h in hits}),
        "hits": hits,
    }


def hit(symbol, slot, instruction, function="0x1000", provider="/System/Test.framework/Test"):
    return {
        "library": provider,
        "symbol": symbol,
        "slot_vm_address": slot,
        "instruction": instruction,
        "function_address": function,
        "segment": "__DATA_CONST",
    }


class ImportInventoryTests(unittest.TestCase):
    def test_repeated_instruction_refs_are_not_counted_as_distinct_slots(self):
        doc = xrefs([
            hit("_symbolA", "0x2000", "0x1000"),
            hit("_symbolA", "0x2000", "0x1004"),
        ])
        validate_xrefs(doc, "fixture")
        policy = {
            "baseline": {
                "bundle_id": "com.openai.chat",
                "version": "1.2026.342",
                "build": "48893747825",
                "targets": ["ios15", "ios16_2"],
            },
            "dependencies": [{
                "provider": "/System/Test.framework/Test",
                "disposition": {"ios15": "review", "ios16_2": "review"},
                "implementation_status": "not_started",
            }],
        }
        result = build_inventory(doc, xrefs([]), policy, {"run": "test", "commit": "abc"})
        image = result["images"][0]
        self.assertEqual(image["reference_count"], 2)
        self.assertEqual(image["slot_count"], 1)
        self.assertEqual(image["unique_symbol_count"], 1)
        self.assertEqual(image["symbols"][0]["reference_count"], 2)
        self.assertEqual(image["symbols"][0]["slot_count"], 1)
        self.assertEqual(image["symbols"][0]["review_status"],
                         "requires_symbol_level_abi_and_use_classification")

    def test_exact_symbol_policy_is_joined_without_auto_approval(self):
        provider = "/System/Test.framework/Test"
        symbol = "_$sTestExactSymbol"
        doc = xrefs([hit(symbol, "0x2000", "0x1000", provider=provider)])
        policy = {
            "baseline": {
                "bundle_id": "com.openai.chat",
                "version": "1.2026.342",
                "build": "48893747825",
                "targets": ["ios15", "ios16_2"],
            },
            "dependencies": [{
                "provider": provider,
                "disposition": {"ios15": "blocked", "ios16_2": "blocked"},
                "implementation_status": "unresolved",
                "symbol_dispositions": {
                    symbol: {
                        "kind": "swift_async_throwing_method",
                        "ios15": "blocked_no_framework",
                        "ios16_2": "blocked_no_framework",
                        "abi_review": "required",
                        "implementation_status": "unresolved",
                    }
                },
            }],
        }
        result = build_inventory(doc, xrefs([]), policy, {})
        row = result["images"][0]["symbols"][0]
        self.assertEqual(row["symbol_policy"]["kind"], "swift_async_throwing_method")
        self.assertEqual(row["symbol_policy"]["abi_review"], "required")
        self.assertEqual(result["images"][0]["unmatched_symbol_count"], 0)

    def test_unlisted_symbol_stays_unmatched_and_unapproved(self):
        provider = "/System/Test.framework/Test"
        doc = xrefs([hit("_$sUnknown", "0x2000", "0x1000", provider=provider)])
        policy = {
            "baseline": {
                "bundle_id": "com.openai.chat",
                "version": "1.2026.342",
                "build": "48893747825",
                "targets": ["ios15", "ios16_2"],
            },
            "dependencies": [{
                "provider": provider,
                "disposition": {"ios15": "blocked", "ios16_2": "blocked"},
                "implementation_status": "unresolved",
                "symbol_dispositions": {},
            }],
        }
        result = build_inventory(doc, xrefs([]), policy, {})
        row = result["images"][0]["symbols"][0]
        self.assertIsNone(row["symbol_policy"])
        self.assertEqual(result["images"][0]["unmatched_symbol_count"], 1)
        self.assertEqual(row["review_status"],
                         "requires_symbol_level_abi_and_use_classification")

    def test_rejects_inconsistent_reference_count(self):
        doc = xrefs([hit("_symbolA", "0x2000", "0x1000")])
        doc["reference_count"] = 2
        with self.assertRaisesRegex(ValueError, "hit count"):
            validate_xrefs(doc, "fixture")

    def test_rejects_inconsistent_slot_count(self):
        doc = xrefs([hit("_symbolA", "0x2000", "0x1000")])
        doc["referenced_slot_count"] = 2
        with self.assertRaisesRegex(ValueError, "unique slot count"):
            validate_xrefs(doc, "fixture")

    def test_does_not_auto_approve_any_symbol(self):
        doc = xrefs([hit("_symbolA", "0x2000", "0x1000")])
        policy = {
            "baseline": {
                "bundle_id": "com.openai.chat",
                "version": "1.2026.342",
                "build": "48893747825",
                "targets": ["ios15", "ios16_2"],
            },
            "dependencies": [],
        }
        result = build_inventory(doc, xrefs([]), policy, {})
        self.assertEqual(
            result["images"][0]["symbols"][0]["review_status"],
            "requires_symbol_level_abi_and_use_classification",
        )
        self.assertEqual(result["images"][0]["implementation_status"],
                         "unclassified_provider")


if __name__ == "__main__":
    unittest.main()
