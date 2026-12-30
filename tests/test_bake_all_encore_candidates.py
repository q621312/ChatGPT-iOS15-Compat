import json
import tempfile
import unittest
from pathlib import Path

from scripts.bake_all_encore_candidates import bake_all_candidates


def candidate_svg():
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 30">'
        '<g id="s" transform="matrix(0.17 0 0 0.17 0 14.489)">'
        '<path d="M0 0 L10 10"/></g></svg>'
        '<!-- -sfsymbols- -->'
    ).encode()


class BakeAllEncoreCandidatesTests(unittest.TestCase):
    def test_bakes_only_supported_files_and_reports_unchanged(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            data.mkdir()
            (data / "012-dot-blossie.svg").write_bytes(candidate_svg())
            (data / "013-unmatched.svg").write_text("<svg>" + (" " * 70) + "</svg>")
            manifest = root / "raw-manifest.json"
            manifest.write_text(json.dumps({
                "files": [
                    {"index": 12, "file": "0012_dot-blossie.svg"},
                    {"index": 13, "file": "0013_unmatched.svg"},
                ]
            }))
            report = bake_all_candidates(str(data), str(manifest), expected_count=1)
            self.assertEqual(report["baked_count"], 1)
            self.assertEqual(report["total_svg_count"], 2)
            self.assertEqual(report["expected_changed_files"], ["0012_dot-blossie.svg"])
            self.assertEqual(report["status_counts"]["missing_sfsymbols_marker"], 1)

    def test_rejects_incomplete_expected_count(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            data.mkdir()
            (data / "012-dot-blossie.svg").write_bytes(candidate_svg())
            manifest = root / "raw-manifest.json"
            manifest.write_text(json.dumps({"files": [{"index": 12, "file": "0012.svg"}]}))
            with self.assertRaises(ValueError):
                bake_all_candidates(str(data), str(manifest), expected_count=2)


if __name__ == "__main__":
    unittest.main()
