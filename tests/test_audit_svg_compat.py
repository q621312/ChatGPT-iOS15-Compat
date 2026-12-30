import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_svg_compat import classify_svg


class SVGCompatibilityAuditTests(unittest.TestCase):
    def test_exact_encore_group_and_marker_is_candidate(self):
        svg = b'<svg><metadata>-sfsymbols-</metadata><g id="s" transform="matrix(2 0 0 2 1 3)"><path d="M0 0"/></g></svg>'
        result = classify_svg(svg, "candidate.svg")
        self.assertEqual(result["status"], "encore_transform_candidate")

    def test_scale_transform_is_not_matched_by_current_hook(self):
        svg = b'<svg><g transform="scale(2)"><path d="M0 0"/></g></svg>'
        result = classify_svg(svg, "scale.svg")
        self.assertEqual(result["status"], "transformed_group_not_matched_by_encore")

    def test_rotated_or_skewed_matrix_is_not_supported(self):
        svg = b'<svg><metadata>-sfsymbols-</metadata><g id="s" transform="matrix(1 0.2 0 1 0 0)"/></svg>'
        result = classify_svg(svg)
        self.assertEqual(result["status"], "encore_group_shape_but_transform_unsupported")

    def test_invalid_svg_is_reported_without_crashing(self):
        result = classify_svg(b"<svg><g>", "broken.svg")
        self.assertEqual(result["status"], "invalid_svg")


if __name__ == "__main__":
    unittest.main()
