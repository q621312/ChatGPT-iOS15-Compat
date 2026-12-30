import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_compatibility_policy import validate_policy


class CompatibilityPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = json.loads(
            (ROOT / "compat" / "compatibility-policy.json").read_text(encoding="utf-8")
        )

    def test_current_manifest_is_valid(self):
        self.assertEqual(validate_policy(self.policy), [])

    def test_absent_framework_cannot_be_marked_native(self):
        policy = copy.deepcopy(self.policy)
        policy["dependencies"][2]["disposition"]["ios15"] = "native"
        self.assertTrue(any("absent provider cannot be marked native" in e
                            for e in validate_policy(policy)))

    def test_zero_return_stub_requires_call_only_abi_proof(self):
        policy = copy.deepcopy(self.policy)
        dep = policy["dependencies"][4]
        dep["action"] = "zero_return_stub"
        dep["proof"] = {"core_framework": True, "ordinary_function": True}
        self.assertTrue(any("zero-return stub lacks proof" in e for e in validate_policy(policy)))

    def test_inert_feature_module_requires_explicit_feature_loss(self):
        policy = copy.deepcopy(self.policy)
        dep = policy["dependencies"][0]
        dep["action"] = "inert_feature_module"
        dep["proof"] = {"feature_gate_proven": True}
        self.assertTrue(any("must declare the feature as unavailable" in e
                            for e in validate_policy(policy)))

    def test_implemented_status_requires_evidence(self):
        policy = copy.deepcopy(self.policy)
        policy["dependencies"][3]["implementation_status"] = "implemented"
        self.assertTrue(any("implemented status requires implementation_evidence" in e
                            for e in validate_policy(policy)))

    def test_every_imported_financekit_symbol_requires_exact_disposition(self):
        policy = copy.deepcopy(self.policy)
        finance = next(d for d in policy["dependencies"] if d["name"] == "FinanceKit")
        missing = finance["evidence"]["imported_symbols"][0]
        del finance["symbol_dispositions"][missing]
        self.assertTrue(any("imported symbol lacks exact disposition" in e
                            for e in validate_policy(policy)))

    def test_symbol_cannot_be_implemented_before_abi_review(self):
        policy = copy.deepcopy(self.policy)
        finance = next(d for d in policy["dependencies"] if d["name"] == "FinanceKit")
        symbol = finance["evidence"]["imported_symbols"][0]
        finance["symbol_dispositions"][symbol]["implementation_status"] = "implemented"
        finance["symbol_dispositions"][symbol]["implementation_evidence"] = "unverified"
        self.assertTrue(any("cannot be implemented before ABI review" in e
                            for e in validate_policy(policy)))

    def test_minimum_os_only_shortcut_is_forbidden(self):
        policy = copy.deepcopy(self.policy)
        policy["rewrite_invariants"]["no_minimum_os_only_patch"] = False
        self.assertTrue(any("no_minimum_os_only_patch" in e for e in validate_policy(policy)))


if __name__ == "__main__":
    unittest.main()
