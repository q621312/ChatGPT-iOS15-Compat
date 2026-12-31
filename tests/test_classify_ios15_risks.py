import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "classify_ios15_risks.py"
spec = importlib.util.spec_from_file_location("classify_ios15_risks", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class LoadCommandTests(unittest.TestCase):
    def test_strong_and_weak_framework_loads(self):
        text = """Load command 12
          cmd LC_LOAD_DYLIB
         name /System/Library/Frameworks/Charts.framework/Charts (offset 24)
Load command 13
          cmd LC_LOAD_WEAK_DYLIB
         name /System/Library/Frameworks/DeclaredAgeRange.framework/DeclaredAgeRange (offset 24)
"""
        kinds = mod.load_kinds(text)
        self.assertEqual(kinds["/System/Library/Frameworks/Charts.framework/Charts"], "strong")
        self.assertEqual(kinds["/System/Library/Frameworks/DeclaredAgeRange.framework/DeclaredAgeRange"], "weak")

    def test_framework_name(self):
        self.assertEqual(mod.framework_name("/System/Library/Frameworks/CoreTransferable.framework/CoreTransferable"), "CoreTransferable")
        self.assertIsNone(mod.framework_name("/usr/lib/libobjc.A.dylib"))

if __name__ == "__main__":
    unittest.main()
