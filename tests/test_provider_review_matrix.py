import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from build_provider_review_matrix import build_matrix, render_markdown


def fixture():
    return {
        "audit": {"macho_images_parsed": 19},
        "summary": {"matched_symbol_count": 3},
        "symbols": [
            {
                "provider": "/System/Library/Frameworks/AppIntents.framework/AppIntents",
                "mangled_name": "$s4Demo5IntentV",
                "symbol_kind": "swift_metadata",
                "slot_count": 2, "strong_import_count": 1, "weak_import_count": 1,
                "implementation_status": "not_started",
                "dependency_disposition": "feature_surface_isolation_required",
                "slots": [
                    {"image_path": "Payload/App", "file_offset": "0x100", "weak_import": False},
                    {"image_path": "Payload/Widget", "file_offset": "0x200", "weak_import": True},
                ],
            },
            {
                "provider": "/System/Library/Frameworks/AppIntents.framework/AppIntents",
                "mangled_name": "$s4Demo6ActionV",
                "symbol_kind": "unclassified_swift_symbol",
                "slot_count": 1, "strong_import_count": 1, "weak_import_count": 0,
                "implementation_status": "not_started",
                "slots": [{"image_path": "Payload/App", "file_offset": "0x300", "weak_import": False}],
            },
            {
                "provider": "/System/Library/Frameworks/Other.framework/Other",
                "mangled_name": "$s4Demo5OtherV",
                "slot_count": 1, "strong_import_count": 1, "weak_import_count": 0,
                "slots": [{"image_path": "Payload/App", "weak_import": False}],
            },
        ],
    }


class ProviderReviewMatrixTests(unittest.TestCase):
    def test_groups_symbols_and_slots_by_image(self):
        matrix = build_matrix({"ios15": fixture()})
        target = matrix["targets"]["ios15"]
        self.assertEqual(target["provider_symbol_count"], 2)
        self.assertEqual(target["provider_slot_count"], 3)
        images = {x["image_path"]: x for x in target["images"]}
        self.assertEqual(images["Payload/App"]["unique_symbols"], 2)
        self.assertEqual(images["Payload/App"]["slot_count"], 2)
        self.assertEqual(images["Payload/App"]["strong_slots"], 2)
        self.assertEqual(images["Payload/Widget"]["weak_slots"], 1)

    def test_does_not_infer_runtime_reachability_or_authorize_rewrites(self):
        matrix = build_matrix({"ios15": fixture()})
        self.assertFalse(matrix["safety"]["caller_reachability_inferred"])
        self.assertEqual(matrix["safety"]["redirects_authorized"], 0)
        self.assertEqual(matrix["safety"]["stubs_authorized"], 0)
        for item in matrix["targets"]["ios15"]["symbols"]:
            self.assertEqual(item["runtime_reachability"], "not_established")

    def test_markdown_reports_limitations(self):
        rendered = render_markdown(build_matrix({"ios15": fixture()}))
        self.assertIn("Import presence is not proof", rendered)
        self.assertIn("Not present in fixup inventory", rendered)


if __name__ == "__main__":
    unittest.main()
