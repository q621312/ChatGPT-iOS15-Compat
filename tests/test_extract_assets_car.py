import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from extract_assets_car import extract_catalogs


class ExtractAssetsCarTests(unittest.TestCase):
    def make_ipa(self, members):
        temp = tempfile.NamedTemporaryFile(suffix=".ipa", delete=False)
        temp.close()
        with zipfile.ZipFile(temp.name, "w") as archive:
            for name, data in members.items():
                archive.writestr(name, data)
        self.addCleanup(Path(temp.name).unlink, missing_ok=True)
        return temp.name

    def test_extracts_all_catalogs_and_preserves_bundle_paths(self):
        first = b"CAR-main"
        second = b"CAR-feature"
        ipa = self.make_ipa({
            "Payload/App.app/Assets.car": first,
            "Payload/App.app/Frameworks/Feature.framework/Assets.car": second,
            "Payload/App.app/Info.plist": b"plist",
        })
        with tempfile.TemporaryDirectory() as output:
            result = extract_catalogs(ipa, output)
            self.assertEqual(result["catalog_count"], 2)
            self.assertEqual(
                (Path(output) / "Payload/App.app/Assets.car").read_bytes(),
                first,
            )
            self.assertEqual(
                (Path(output) / "Payload/App.app/Frameworks/Feature.framework/Assets.car").read_bytes(),
                second,
            )
            self.assertEqual(
                result["catalogs"][0]["sha256"],
                hashlib.sha256(first).hexdigest(),
            )
            manifest = json.loads((Path(output) / "assets-car-manifest.json").read_text())
            self.assertEqual(manifest["catalog_count"], 2)

    def test_rejects_path_traversal(self):
        ipa = self.make_ipa({"../escape/Assets.car": b"unsafe"})
        with tempfile.TemporaryDirectory() as output:
            with self.assertRaises(ValueError):
                extract_catalogs(ipa, output)


if __name__ == "__main__":
    unittest.main()
