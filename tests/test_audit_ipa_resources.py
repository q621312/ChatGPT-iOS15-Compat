import plistlib
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_ipa_resources import inventory


class IPAResourceInventoryTests(unittest.TestCase):
    def make_ipa(self, members):
        temp = tempfile.NamedTemporaryFile(suffix=".ipa", delete=False)
        temp.close()
        with zipfile.ZipFile(temp.name, "w") as archive:
            for name, data in members.items():
                archive.writestr(name, data)
        self.addCleanup(Path(temp.name).unlink, missing_ok=True)
        return temp.name

    def test_counts_fonts_assets_and_loose_svg(self):
        info = plistlib.dumps({"CFBundleIdentifier": "com.example.app", "MinimumOSVersion": "16.2"})
        path = self.make_ipa({
            "Payload/App.app/Info.plist": info,
            "Payload/App.app/font.otf": b"OTTO",
            "Payload/App.app/Assets.car": b"CAR!",
            "Payload/App.app/Icon.svg": b"<svg/>",
        })
        result = inventory(path)
        self.assertEqual(result["font_file_count"], 1)
        self.assertEqual(result["asset_catalog_count"], 1)
        self.assertEqual(result["loose_svg_count"], 1)
        self.assertEqual(result["plists_with_font_registration"], [])

    def test_detects_nested_plist_font_registration(self):
        info = plistlib.dumps({
            "CFBundleIdentifier": "com.example.feature",
            "UIAppFonts": ["Fonts/Example.ttf"],
        })
        path = self.make_ipa({
            "Payload/App.app/Frameworks/Feature.framework/Info.plist": info,
            "Payload/App.app/Frameworks/Feature.framework/Fonts/Example.ttf": b"font",
        })
        result = inventory(path)
        self.assertEqual(
            result["plists_with_font_registration"],
            ["Payload/App.app/Frameworks/Feature.framework/Info.plist"],
        )
        self.assertEqual(result["font_file_count"], 1)

    def test_does_not_claim_to_decode_assets_car(self):
        path = self.make_ipa({"Payload/App.app/Assets.car": b"not-a-real-car"})
        result = inventory(path)
        self.assertTrue(any("not decoded" in item for item in result["limitations"]))


if __name__ == "__main__":
    unittest.main()
