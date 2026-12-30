import json
import tempfile
import unittest
from pathlib import Path

from scripts.compare_car_semantics import compare_catalogs, normalize_catalog


class CoreUISemanticComparisonTests(unittest.TestCase):
    def sample(self):
        return {
            "bom": {"index_offset": 100, "block_count": 10},
            "header": {"rendition_count": 1, "coreui_version": 1011},
            "facets": [{"name": "Icon"}],
            "renditions": [{
                "asset_name": "OpenAI/Symbols/voice",
                "key": [{"type": 1, "value": 2}],
                "csi": {
                    "bitmap_lengths": [100],
                    "tlvs": [{"type": 1006, "name": "Orientation"}, {"type": 1004, "name": "Blend"}, {"type": 1010, "name": "Internal Link", "hex": "010203", "linked_key": [{"type": 1, "value": 9}, {"type": 7, "value": 1}, {"type": 12, "value": 1}]}],
                    "payload": {"tag": "RAWD", "length": 100, "declared_length": 90},
                },
            }],
        }

    def test_ignores_storage_offsets_lengths_and_tlv_order(self):
        a = self.sample()
        b = self.sample()
        b["bom"]["index_offset"] = 200
        b["bom"]["block_count"] = 3
        b["renditions"][0]["csi"]["bitmap_lengths"] = [120]
        b["renditions"][0]["csi"]["payload"]["length"] = 120
        b["renditions"][0]["csi"]["payload"]["declared_length"] = 110
        b["renditions"][0]["csi"]["tlvs"].reverse()
        b["renditions"][0]["csi"]["tlvs"][0].get("linked_key", []).reverse()
        b["renditions"][0]["csi"]["tlvs"][0]["hex"] = "030201"
        self.assertEqual(normalize_catalog(a), normalize_catalog(b))

    def test_detects_semantic_rendition_change(self):
        a = self.sample()
        b = self.sample()
        b["renditions"][0]["key"][0]["value"] = 99
        self.assertNotEqual(normalize_catalog(a), normalize_catalog(b))

    def test_file_comparison_reports_matching_rendition_census(self):
        a = self.sample()
        b = self.sample()
        with tempfile.TemporaryDirectory() as temp:
            ap = Path(temp) / "a.json"
            bp = Path(temp) / "b.json"
            ap.write_text(json.dumps(a))
            bp.write_text(json.dumps(b))
            report = compare_catalogs(str(ap), str(bp))
        self.assertTrue(report["semantic_metadata_equal"])
        self.assertEqual(report["original_rendition_count"], 1)


if __name__ == "__main__":
    unittest.main()
