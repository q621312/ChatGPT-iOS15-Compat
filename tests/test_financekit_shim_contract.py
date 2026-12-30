import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "compat" / "financekit" / "FinanceKitUnavailable.swift"
POLICY = ROOT / "compat" / "compatibility-policy.json"


class FinanceKitShimContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.policy = json.loads(POLICY.read_text(encoding="utf-8"))
        cls.finance = next(d for d in cls.policy["dependencies"]
                           if d["name"] == "FinanceKit")

    def test_exports_observed_enum_cases(self):
        for token in (
            "public enum AuthorizationStatus",
            "case authorized",
            "case notDetermined",
            "case denied",
            "public enum DataType",
            "case financialData",
            "public enum BackgroundDataType",
            "case transactions",
            "case accountBalances",
            "case accounts",
            "public enum UpdateFrequency",
            "case hourly",
        ):
            with self.subTest(token=token):
                self.assertIn(token, self.source)

    def test_declares_the_demangled_finance_store_type(self):
        self.assertIn("public final class FinanceStore", self.source)
        self.assertNotIn("public final class Store", self.source)

    def test_async_methods_match_observed_import_surface(self):
        self.assertIn(
            "public func authorizationStatus() async throws -> AuthorizationStatus",
            self.source,
        )
        self.assertIn(
            "public func requestAuthorization() async throws -> AuthorizationStatus",
            self.source,
        )

    def test_does_not_claim_unimported_is_data_available_api(self):
        self.assertNotIn("isDataAvailable", self.source)
        self.assertIs(self.finance["evidence"]["is_data_available_imported"], False)

    def test_remains_unbuilt_and_unshipped(self):
        self.assertIn("NOT YET LINKED OR DEVICE-TESTED", self.source)
        self.assertNotEqual(self.finance["implementation_status"], "implemented")
        self.assertIn("async_authorization_semantics",
                      self.finance["disposition"]["ios15"])
        self.assertIn("async_authorization_semantics",
                      self.finance["disposition"]["ios16_2"])


if __name__ == "__main__":
    unittest.main()
