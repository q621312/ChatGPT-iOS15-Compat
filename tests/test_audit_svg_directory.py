import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_svg_directory import audit_directory


class SVGDirectoryAuditTests(unittest.TestCase):
    def test_audits_recursive_svg_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bundle-a").mkdir()
            (root / "bundle-b" / "nested").mkdir(parents=True)
            (root / "bundle-a" / "candidate.svg").write_text(
                '<svg><metadata>-sfsymbols-</metadata><g id="s" transform="matrix(2 0 0 2 0 0)"/></svg>',
                encoding="utf-8",
            )
            (root / "bundle-b" / "nested" / "scale.svg").write_text(
                '<svg><g transform="scale(2)"/></svg>',
                encoding="utf-8",
            )
            result = audit_directory(tmp)
            self.assertEqual(result["svg_count"], 2)
            self.assertEqual(len(result["encore_transform_candidates"]), 1)
            self.assertEqual(result["status_counts"]["transformed_group_not_matched_by_encore"], 1)

    def test_empty_directory_is_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = audit_directory(tmp)
            self.assertEqual(result["svg_count"], 0)
            self.assertEqual(result["status_counts"], {})


if __name__ == "__main__":
    unittest.main()
