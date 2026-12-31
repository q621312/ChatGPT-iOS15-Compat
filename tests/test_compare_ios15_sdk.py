import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "compare_ios15_sdk.py"
spec = importlib.util.spec_from_file_location("compare_ios15_sdk", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class TBDParsingTests(unittest.TestCase):
    def parse(self, sample, filename="fixture.tbd"):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / filename
            path.write_text(sample)
            return mod.symbols_from_tbd(path)

    def test_tapi_v4_nested_inline_symbols(self):
        sample = """--- !tapi-tbd
tbd-version: 4
exports:
  - targets: [ arm64-ios ]
    symbols: [ _UIApplicationMain, _OBJC_CLASS_$_UIView, _$s4Test3fooyyF ]
    objc-classes: [ UIView ]
"""
        found = self.parse(sample)
        self.assertIn("_UIApplicationMain", found)
        self.assertIn("_OBJC_CLASS_$_UIView", found)
        self.assertIn("_$s4Test3fooyyF", found)

    def test_tapi_v4_nested_block_symbols_and_sibling_property(self):
        sample = """exports:
  - targets: [ arm64-ios ]
    symbols:
      - _UIApplicationMain
      - _NSLog
    objc-classes:
      - UIView
"""
        self.assertEqual(self.parse(sample), {"_UIApplicationMain", "_NSLog"})

    def test_legacy_top_level_symbols(self):
        sample = """tbd-version: 2
symbols:
  - _malloc
  - _free
"""
        self.assertEqual(self.parse(sample), {"_malloc", "_free"})

    def test_undefined_symbol_parser(self):
        output = """                 U _UIApplicationMain
                 U _$s4Test3fooyyF
"""
        self.assertEqual(
            mod.undefined_symbols(output),
            {"_UIApplicationMain", "_$s4Test3fooyyF"},
        )

if __name__ == "__main__":
    unittest.main()
