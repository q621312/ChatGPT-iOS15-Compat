import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_car_metadata import audit_metadata


class CARMetadataAuditTests(unittest.TestCase):
    def test_summarizes_coreui_and_symbol_renditions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            catalog = root / "app" / "catalog.json"
            catalog.parent.mkdir()
            data = {
                "header": {"coreui_version": 1011, "rendition_count": 2},
                "extended_metadata": {"deployment_platform": "ios", "deployment_platform_version": "18.0"},
                "facets": [{
                    "name": "OpenAI/Symbols/codex",
                    "attributes": [{"name": "Identifier", "value": 42}],
                }],
                "renditions": [
                    {
                        "key": [{"name": "Identifier", "value": 42}, {"name": "Deployment Target", "value": 5}],
                        "csi": {"layout": 1017, "layout_name": "Unknown 1017", "pixel_format": " GVS", "flags": {"vector_based": True}},
                    },
                    {
                        "key": [{"name": "Identifier", "value": 42}, {"name": "Deployment Target", "value": 5}],
                        "csi": {"layout": 1003, "layout_name": "Internal Reference", "pixel_format": "GA8 ", "flags": {}},
                    },
                ],
            }
            catalog.write_text(json.dumps(data), encoding="utf-8")
            result = audit_metadata(tmp)
            self.assertEqual(result["catalog_count"], 1)
            self.assertEqual(result["coreui_version_counts"], {"1011": 1})
            self.assertEqual(len(result["target_symbols"]), 1)
            row = result["target_symbols"][0]
            self.assertEqual(row["rendition_count"], 2)
            self.assertEqual({x["layout_id"] for x in row["layout_counts"]}, {1003, 1017})
            self.assertTrue(any("raw enum values" in x for x in result["interpretation_limits"]))

    def test_empty_metadata_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = audit_metadata(tmp)
            self.assertEqual(result["catalog_count"], 0)
            self.assertEqual(result["target_symbols"], [])


if __name__ == "__main__":
    unittest.main()
