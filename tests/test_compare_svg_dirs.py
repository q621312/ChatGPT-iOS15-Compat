import tempfile
import unittest
from pathlib import Path

from scripts.compare_svg_dirs import compare_directories


class CompareSvgDirectoriesTests(unittest.TestCase):
    def test_only_expected_svg_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            original = root / "original"
            rebuilt = root / "rebuilt"
            original.mkdir()
            rebuilt.mkdir()
            (original / "0012_dot-blossie.svg").write_text("<svg>old</svg>")
            (rebuilt / "0012_dot-blossie.svg").write_text("<svg>new</svg>")
            (original / "0013_voice.svg").write_text("<svg>same</svg>")
            (rebuilt / "0013_voice.svg").write_text("<svg>same</svg>")
            report = compare_directories(
                str(original), str(rebuilt), "0012_dot-blossie.svg"
            )
            self.assertTrue(report["exactly_expected_file_changed"])
            self.assertEqual(report["original_svg_count"], 2)

    def test_multiple_expected_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            original = root / "original"
            rebuilt = root / "rebuilt"
            original.mkdir()
            rebuilt.mkdir()
            for name in ("a.svg", "b.svg", "c.svg"):
                (original / name).write_text("<svg>old</svg>")
                (rebuilt / name).write_text("<svg>new</svg>" if name != "c.svg" else "<svg>old</svg>")
            report = compare_directories(
                str(original), str(rebuilt), ["a.svg", "b.svg"]
            )
            self.assertTrue(report["exactly_expected_file_changed"])
            self.assertEqual(report["changed_svg_files"], ["a.svg", "b.svg"])

    def test_rejects_missing_or_added_rendition(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            original = root / "original"
            rebuilt = root / "rebuilt"
            original.mkdir()
            rebuilt.mkdir()
            (original / "one.svg").write_text("<svg/>")
            with self.assertRaises(ValueError):
                compare_directories(str(original), str(rebuilt), "one.svg")


if __name__ == "__main__":
    unittest.main()
