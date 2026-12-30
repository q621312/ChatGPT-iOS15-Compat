import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from plan_import_rewrites import build_plan


PROVIDER = "/System/Test.framework/Test"
SYMBOL = "_$s4Test6sampleyyF"


def inventory():
    return {"symbols": [{
        "provider": PROVIDER, "mangled_name": SYMBOL,
        "symbol_kind": "swift_async_entrypoint",
        "reference_count": 2, "slot_count": 1, "safe_to_stub": False,
    }]}


def policy(disposition):
    return {"dependencies": [{
        "name": "Test", "provider": PROVIDER,
        "symbol_dispositions": {SYMBOL: disposition},
    }]}


def export(abi_verified=True):
    return {"exports": [{
        "provider": PROVIDER, "mangled_name": SYMBOL,
        "exported_name": SYMBOL, "compatibility_library": "CompatTest",
        "abi_verified": abi_verified, "target": "ios15",
    }]}


class RewritePlannerTests(unittest.TestCase):
    def ready_disposition(self):
        return {
            "ios15": "redirect_to_verified_backport",
            "ios16_2": "blocked",
            "abi_review": "complete",
            "implementation_status": "implemented_verified",
            "implementation_evidence": ["test-report:abi-001", "symbol-audit:42"],
        }

    def test_default_unresolved_symbol_is_blocked(self):
        disposition = {
            "ios15": "blocked", "abi_review": "required",
            "implementation_status": "unresolved",
        }
        result = build_plan(inventory(), policy(disposition), export(), "ios15")
        self.assertEqual(result["planned_rewrite_count"], 0)
        self.assertEqual(result["blocked_symbol_count"], 1)
        self.assertIn("target_policy_does_not_authorize_redirect",
                      result["blocked_symbols"][0]["reasons"])

    def test_exact_fully_verified_export_can_be_planned_not_applied(self):
        result = build_plan(inventory(), policy(self.ready_disposition()),
                            export(), "ios15")
        self.assertEqual(result["planned_rewrite_count"], 1)
        self.assertEqual(result["planned_rewrites"][0]["action"],
                         "redirect_import_to_verified_export")
        self.assertEqual(result["mode"], "dry_run_only_no_macho_mutation")

    def test_missing_exact_export_blocks_even_with_policy_approval(self):
        result = build_plan(inventory(), policy(self.ready_disposition()),
                            {"exports": []}, "ios15")
        self.assertEqual(result["planned_rewrite_count"], 0)
        self.assertIn("no_exact_provider_and_symbol_export",
                      result["blocked_symbols"][0]["reasons"])

    def test_unverified_export_blocks(self):
        result = build_plan(inventory(), policy(self.ready_disposition()),
                            export(False), "ios15")
        self.assertEqual(result["planned_rewrite_count"], 0)
        self.assertIn("export_abi_not_verified",
                      result["blocked_symbols"][0]["reasons"])

    def test_incomplete_evidence_blocks(self):
        disposition = self.ready_disposition()
        disposition["implementation_evidence"] = []
        result = build_plan(inventory(), policy(disposition), export(), "ios15")
        self.assertEqual(result["planned_rewrite_count"], 0)
        self.assertIn("missing_implementation_evidence",
                      result["blocked_symbols"][0]["reasons"])

    def test_unknown_provider_and_symbol_cannot_be_approved_by_name_only(self):
        inv = inventory()
        inv["symbols"][0]["provider"] = "/System/Other.framework/Other"
        result = build_plan(inv, policy(self.ready_disposition()), export(), "ios15")
        self.assertEqual(result["planned_rewrite_count"], 0)
        self.assertIn("provider_not_in_policy", result["blocked_symbols"][0]["reasons"])

    def test_target_specific_export_mismatch_blocks(self):
        result = build_plan(inventory(), policy(self.ready_disposition()),
                            export(), "ios16_2")
        self.assertEqual(result["planned_rewrite_count"], 0)
        self.assertIn("target_policy_does_not_authorize_redirect",
                      result["blocked_symbols"][0]["reasons"])


if __name__ == "__main__":
    unittest.main()
