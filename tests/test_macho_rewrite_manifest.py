import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from build_macho_rewrite_manifest import build_manifest


PROVIDER = "/System/Test.framework/Test"
SYMBOL = "_test_api"


def slot(**overrides):
    value = {
        "image_path": "Payload/ChatGPT.app/ChatGPT",
        "image_slice": "arm64",
        "file_offset": 4096,
        "vm_address": 0x100001000,
        "slot_source": "chained_fixups",
        "slot_kind": "bind",
        "import_index": 7,
        "library_ordinal": 3,
        "pointer_format": 2,
        "weak_import": False,
        "addend": 0,
        "authenticated": True,
        "auth_key": "IA",
        "auth_diversity": 17,
        "auth_addr_div": True,
        "pointer_addend": 0,
    }
    value.update(overrides)
    return value


def inventory(slot_rows=None):
    return {
        "mode": "read_only_fixup_slot_inventory",
        "target": "ios15",
        "binary_mutated": False,
        "symbols": [{
            "provider": PROVIDER,
            "mangled_name": SYMBOL,
            "symbol_kind": "c_function",
            "slot_count": len(slot_rows if slot_rows is not None else [slot()]),
            "safe_to_stub": False,
            "slots": slot_rows if slot_rows is not None else [slot()],
        }],
    }


def policy():
    return {"dependencies": [{
        "provider": PROVIDER,
        "symbol_dispositions": {SYMBOL: {
            "ios15": "redirect_to_verified_backport",
            "ios16_2": "blocked",
            "abi_review": "complete",
            "implementation_status": "implemented_verified",
            "implementation_evidence": ["abi-test:fixture-1"],
        }},
    }]}


def exports():
    return {"exports": [{
        "provider": PROVIDER,
        "mangled_name": SYMBOL,
        "exported_name": SYMBOL,
        "compatibility_library": "/usr/lib/CompatTest.dylib",
        "abi_verified": True,
        "target": "ios15",
    }]}


class MachORewriteManifestTests(unittest.TestCase):
    def test_exact_approved_chained_import_produces_per_image_plan(self):
        result = build_manifest(inventory(), policy(), exports(), "ios15")
        self.assertEqual(result["authorized_import_rewrite_count"], 1)
        image = result["images"][0]
        self.assertEqual(image["add_load_command"]["command"], "LC_LOAD_DYLIB")
        op = image["import_rewrites"][0]
        self.assertEqual(op["import_index"], 7)
        self.assertEqual(op["old_library_ordinal"], 3)
        self.assertEqual(op["new_library_ordinal"],
                         "ordinal_of_appended_compatibility_load_command")
        self.assertTrue(op["slots"][0]["authenticated"])
        self.assertEqual(op["slots"][0]["auth_key"], "IA")
        self.assertFalse(result["safety"]["binary_mutated"])

    def test_missing_exact_export_is_blocked(self):
        result = build_manifest(inventory(), policy(), {"exports": []}, "ios15")
        self.assertEqual(result["authorized_import_rewrite_count"], 0)
        self.assertIn("no_exact_compatibility_export", result["blocked"][0]["reasons"])

    def test_unverified_abi_is_blocked(self):
        manifest = exports()
        manifest["exports"][0]["abi_verified"] = False
        result = build_manifest(inventory(), policy(), manifest, "ios15")
        self.assertEqual(result["authorized_import_rewrite_count"], 0)
        self.assertIn("compatibility_export_abi_unverified",
                      result["blocked"][0]["reasons"])

    def test_classic_bind_slot_is_not_planned_by_chained_rewriter(self):
        result = build_manifest(
            inventory([slot(slot_source="classic_dyld_bind")]), policy(), exports(), "ios15"
        )
        self.assertEqual(result["authorized_import_rewrite_count"], 0)
        self.assertTrue(any("not_exclusively_chained_bind_fixups" in reason
                            for reason in result["blocked"][0]["reasons"]))

    def test_missing_import_index_blocks_rewrite(self):
        result = build_manifest(
            inventory([slot(import_index=None)]), policy(), exports(), "ios15"
        )
        self.assertEqual(result["authorized_import_rewrite_count"], 0)
        self.assertIn("missing_import_index", result["blocked"][0]["reasons"][0])

    def test_provider_and_symbol_are_matched_exactly(self):
        manifest = exports()
        manifest["exports"][0]["provider"] = "/System/Other.framework/Other"
        result = build_manifest(inventory(), policy(), manifest, "ios15")
        self.assertEqual(result["authorized_import_rewrite_count"], 0)
        self.assertIn("no_exact_compatibility_export", result["blocked"][0]["reasons"])

    def test_target_mismatch_blocks_rewrite(self):
        inv = inventory()
        inv["target"] = "ios16_2"
        result = build_manifest(inv, policy(), exports(), "ios16_2")
        self.assertEqual(result["authorized_import_rewrite_count"], 0)
        self.assertIn("target_policy_does_not_authorize_redirect",
                      result["blocked"][0]["reasons"])

    def test_non_read_only_inventory_is_rejected(self):
        inv = inventory()
        inv["binary_mutated"] = True
        with self.assertRaises(ValueError):
            build_manifest(inv, policy(), exports(), "ios15")


if __name__ == "__main__":
    unittest.main()
