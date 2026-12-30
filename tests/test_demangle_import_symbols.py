import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from demangle_import_symbols import build_report, classify_demangled_name


def xrefs(hits):
    return {
        "reference_count": len(hits),
        "referenced_slot_count": len({h["slot_vm_address"] for h in hits}),
        "hits": hits,
    }


def hit(symbol, slot, instruction, provider="/System/Test.framework/Test"):
    return {
        "library": provider,
        "symbol": symbol,
        "slot_vm_address": slot,
        "instruction": instruction,
        "function_address": "0x1000",
        "segment": "__DATA_CONST",
    }


class DemangleImportTests(unittest.TestCase):
    def test_classifies_swift_abi_families(self):
        cases = {
            "async function pointer to Module.Type.method() async throws -> Void":
                "swift_async_entrypoint",
            "protocol conformance descriptor for Module.Type : Swift.Error":
                "swift_conformance_metadata",
            "protocol witness table for Module.Type : Module.Protocol":
                "swift_conformance_metadata",
            "type metadata accessor for Module.Type": "swift_type_metadata",
            "opaque type descriptor for some Module.Protocol": "swift_type_metadata",
            "enum case for Module.State.active": "swift_enum_or_static_value",
            "static Module.Options.current.getter": "swift_enum_or_static_value",
            "protocol descriptor for Observation.Observable": "swift_protocol_descriptor",
            "nominal type descriptor for Observation.ObservationRegistrar": "swift_nominal_type_descriptor",
            "type metadata accessor for Observation.ObservationRegistrar": "swift_type_metadata",
            "Observation.ObservationRegistrar.init() -> Observation.ObservationRegistrar": "swift_initializer",
            "Observation.ObservationRegistrar.access<A, B>(_: A, keyPath: Swift.KeyPath<A, B>) -> ()": "swift_function_or_method",
            "unknown mangled output": "unclassified_swift_symbol",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(classify_demangled_name(name), expected)

    def test_build_report_preserves_refs_and_slots_separately(self):
        provider = "/System/Test.framework/Test"
        doc = xrefs([
            hit("_$sOne", "0x2000", "0x1000", provider),
            hit("_$sOne", "0x2000", "0x1004", provider),
        ])
        report = build_report(doc, xrefs([]), {
            "_$sOne": "async function pointer to Test.call() async throws -> Void"
        })
        self.assertEqual(report["totals"], {
            "unique_symbols": 1, "references": 2, "slots": 1
        })
        row = report["symbols"][0]
        self.assertEqual(row["symbol_kind"], "swift_async_entrypoint")
        self.assertFalse(row["safe_to_stub"])
        self.assertEqual(row["compatibility_disposition"], "unresolved_blocker")

    def test_reports_platform_specific_framework_presence_without_approving_symbol(self):
        appintents = build_report(
            xrefs([hit("_$sIntent", "0x2000", "0x1000",
                       "/System/Library/Frameworks/AppIntents.framework/AppIntents")]),
            xrefs([]),
            {"_$sIntent": "type metadata accessor for AppIntents.IntentModes"},
        )["symbols"][0]
        self.assertEqual(appintents["target_framework_state"]["ios15"], "framework_absent")
        self.assertEqual(
            appintents["target_framework_state"]["ios16_2"],
            "framework_present_symbol_availability_unverified",
        )
        self.assertEqual(appintents["compatibility_disposition"], "unresolved_blocker")
        self.assertFalse(appintents["safe_to_stub"])

        finance = build_report(
            xrefs([]),
            xrefs([hit("_$sFinance", "0x3000", "0x2000",
                       "/System/Library/Frameworks/FinanceKit.framework/FinanceKit")]),
            {"_$sFinance": "enum case for FinanceKit.AuthorizationStatus.denied"},
        )["symbols"][0]
        self.assertEqual(finance["target_framework_state"]["ios15"], "framework_absent")
        self.assertEqual(finance["target_framework_state"]["ios16_2"], "framework_absent")

    def test_requires_every_symbol_to_demangle(self):
        doc = xrefs([hit("_$sMissing", "0x2000", "0x1000")])
        with self.assertRaisesRegex(ValueError, "missing demangled result"):
            build_report(doc, xrefs([]), {})

    def test_rejects_inconsistent_xref_counts(self):
        doc = xrefs([hit("_$sOne", "0x2000", "0x1000")])
        doc["referenced_slot_count"] = 2
        with self.assertRaisesRegex(ValueError, "referenced_slot_count mismatch"):
            build_report(doc, xrefs([]), {"_$sOne": "type metadata accessor for Test"})

if __name__ == "__main__":
    unittest.main()
