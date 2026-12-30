import json
import tempfile
import unittest
from pathlib import Path

from scripts.bake_target_symbols import bake_target_symbols


def svg():
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 30">'
        '<g id="s" transform="matrix(0.17 0 0 0.17 0 14.489)">'
        '<path d="M0 0 L10 10"/></g></svg>'
        '<!-- -sfsymbols- -->'
    ).encode()


class BakeTargetSymbolsTests(unittest.TestCase):
    def test_bakes_only_named_symbols_and_maps_carfile_names(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            data.mkdir()
            (data / "012-dot-blossie.svg").write_bytes(svg())
            (data / "013-voice.svg").write_bytes(svg())
            (data / "014-unrelated.svg").write_bytes(svg())
            manifest = root / "raw-manifest.json"
            manifest.write_text(json.dumps({
                "files": [
                    {"index": 12, "asset_name": "OpenAI/Symbols/dot-blossie", "file": "0012_dot-blossie.svg"},
                    {"index": 13, "asset_name": "OpenAI/Symbols/voice", "file": "0013_voice.svg"},
                    {"index": 14, "asset_name": "Other/unrelated", "file": "0014_unrelated.svg"},
                ]
            }))
            report = bake_target_symbols(str(data), str(manifest), expected_count=2)
            self.assertEqual(report["baked_count"], 2)
            self.assertEqual(
                report["expected_changed_files"],
                ["0012_dot-blossie.svg", "0013_voice.svg"],
            )
            self.assertEqual((data / "014-unrelated.svg").read_bytes(), svg())

    def test_fails_if_target_count_is_incomplete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            data.mkdir()
            manifest = root / "raw-manifest.json"
            manifest.write_text(json.dumps({"files": []}))
            with self.assertRaises(ValueError):
                bake_target_symbols(str(data), str(manifest), expected_count=1)


if __name__ == "__main__":
    unittest.main()
