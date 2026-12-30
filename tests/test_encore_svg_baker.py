import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from encore_svg_baker import bake_svg, process_directory


class EncoreSVGBakerTests(unittest.TestCase):
    def svg(self, matrix='matrix(1 0 0 1 0 0)', viewbox='0 0 30 30', marker='-sfsymbols-'):
        return (
            f'<svg viewBox="{viewbox}"><metadata>{marker}</metadata><g id="s" transform="{matrix}">'
            f'<path d="M1 2 L3 4 H5 V6 A2 3 0 0 1 7 8"/></g></svg>'
        ).encode()

    def test_bakes_supported_matrix_and_removes_transform(self):
        result, status = bake_svg(self.svg())
        self.assertEqual(status, "baked")
        text = result.decode()
        self.assertNotIn('transform="matrix(', text)
        self.assertIn('d="M 1 4.7L 3 6.7H 5V 8.7A 2 3 0 0 1 7 10.7"', text)

    def test_does_not_transform_paths_outside_the_matched_group(self):
        data = (
            b'<svg viewBox="0 0 30 30"><metadata>-sfsymbols-</metadata>'
            b'<g id="s" transform="matrix(1 0 0 1 0 0)"><path d="M1 2"/></g>'
            b'<path id="outside" d="M9 10"/></svg>'
        )
        result, status = bake_svg(data)
        self.assertEqual(status, "baked")
        text = result.decode()
        self.assertIn('<path id="outside" d="M9 10"/>', text)
        self.assertIn('<path d="M 1 4.7"/>', text)

    def test_rejects_multiple_matching_groups(self):
        data = (
            b'<svg viewBox="0 0 30 30"><metadata>-sfsymbols-</metadata>'
            b'<g id="s" transform="matrix(1 0 0 1 0 0)"><path d="M1 2"/></g>'
            b'<g id="s" transform="matrix(1 0 0 1 0 0)"><path d="M3 4"/></g></svg>'
        )
        result, status = bake_svg(data)
        self.assertIsNone(result)
        self.assertEqual(status, "multiple_matching_groups")

    def test_rejects_nested_group_without_partial_bake(self):
        data = (
            b'<svg viewBox="0 0 30 30"><metadata>-sfsymbols-</metadata>'
            b'<g id="s" transform="matrix(1 0 0 1 0 0)">'
            b'<g transform="scale(2)"><path d="M1 2"/></g></g></svg>'
        )
        result, status = bake_svg(data)
        self.assertIsNone(result)
        self.assertEqual(status, "nested_groups_unsupported")

    def test_applies_upstream_nine_percent_canvas_offset(self):
        result, status = bake_svg(self.svg(matrix='matrix(0.17 0 0 0.17 0 14.489)'))
        self.assertEqual(status, "baked")
        # 14.489 + 0.09 * 30 = 17.189; y=2 becomes 17.529.
        self.assertIn("17.529", result.decode())

    def test_does_not_touch_missing_marker(self):
        result, status = bake_svg(self.svg(marker="ordinary-svg"))
        self.assertIsNone(result)
        self.assertEqual(status, "missing_sfsymbols_marker")

    def test_rejects_non_uniform_scale(self):
        result, status = bake_svg(self.svg(matrix='matrix(0.5 0 0 0.75 0 0)'))
        self.assertIsNone(result)
        self.assertEqual(status, "non_uniform_or_reflective_scale_unsupported")

    def test_rejects_skew_or_rotation(self):
        result, status = bake_svg(self.svg(matrix='matrix(1 0.2 0 1 0 0)'))
        self.assertIsNone(result)
        self.assertEqual(status, "non_axis_aligned_matrix")

    def test_does_not_touch_non_matching_group(self):
        data = b'<svg><metadata>-sfsymbols-</metadata><g transform="scale(2)"/></svg>'
        result, status = bake_svg(data)
        self.assertIsNone(result)
        self.assertEqual(status, "no_matching_group")

    def test_directory_copies_unchanged_and_bakes_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            dst = Path(tmp) / "dst"
            src.mkdir()
            (src / "match.svg").write_bytes(self.svg())
            (src / "other.svg").write_bytes(self.svg(marker="ordinary"))
            (src / "readme.txt").write_text("keep")
            result = process_directory(str(src), str(dst))
            self.assertEqual(result["svg_count"], 2)
            self.assertEqual(result["baked_count"], 1)
            self.assertNotIn('transform="matrix(', (dst / "match.svg").read_text())
            self.assertEqual((dst / "other.svg").read_bytes(), (src / "other.svg").read_bytes())
            self.assertEqual((dst / "readme.txt").read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
