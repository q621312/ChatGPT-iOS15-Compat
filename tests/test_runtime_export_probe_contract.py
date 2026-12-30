import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "runtime-probe" / "CompatRuntimeExportProbe.swift"
README = ROOT / "runtime-probe" / "README.md"


class RuntimeExportProbeContractTests(unittest.TestCase):
    def test_probe_is_read_only_and_uses_process_global_lookup(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("dlsym(RTLD_DEFAULT, symbol)", source)
        self.assertIn('"binary_mutated": false', source)
        self.assertIn('"libraries_loaded": false', source)
        self.assertIn("dladdr(address, &info)", source)
        self.assertNotIn("mprotect(", source)
        self.assertNotIn("vm_protect(", source)
        self.assertNotIn("memcpy(", source)
        self.assertNotIn("dlopen(", source)
        self.assertNotIn("dlsym(", source.replace("dlsym(RTLD_DEFAULT, symbol)", ""))

    def test_probe_preserves_exact_symbol_spelling_and_reports_environment(self):
        source = SOURCE.read_text(encoding="utf-8")
        for token in (
            '"schema_version": 1',
            '"os": osVersion',
            '"architecture": architecture',
            '"bundle_identifier":',
            '"symbol": symbol',
            '"exported_in_process_global_scope":',
            '"image": image'
        ):
            self.assertIn(token, source)

    def test_documentation_explains_negative_lookup_limitations(self):
        readme = README.read_text(encoding="utf-8")
        self.assertIn("does not prove", readme)
        self.assertIn("not be loaded", readme)
        self.assertIn("iOS 15", readme)
        self.assertIn("iOS 16.2", readme)


if __name__ == "__main__":
    unittest.main()
