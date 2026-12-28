import json
import struct
import tempfile
import unittest
from pathlib import Path


from scripts.audit_initializer_targets import parse_sections, write_json_report


def make_macho(section_name="__mod_init_func", section_type=9):
    name = section_name.encode().ljust(16, b"\0")
    segname = b"__DATA".ljust(16, b"\0")
    section = name + segname + struct.pack("<QQI", 0x1000, 8, 0x200)
    section += struct.pack("<I", 0) + struct.pack("<I", section_type)
    section += bytes(12)
    segment = b"\x19\x00\x00\x00" + struct.pack("<I", 72 + 80)
    segment += b"__DATA".ljust(16, b"\0")
    segment += struct.pack("<QQQQ", 0x1000, 0x1000, 0x200, 8)
    segment += struct.pack("<IIII", 7, 3, 1, 0)
    segment += section
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 6, 1, len(segment), 0, 0)
    return header + segment + bytes(0x200 - 32 - len(segment)) + bytes(8)


class InitializerSectionTests(unittest.TestCase):
    def test_json_report_is_parseable_and_ends_with_real_newline(self):
        report = {"images": [{"image": "main"}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.json"
            write_json_report(report, path)
            content = path.read_text(encoding="utf-8")
            self.assertTrue(content.endswith("\n"))
            self.assertFalse(content.endswith("\\n"))
            self.assertEqual(json.loads(content), report)


    def test_extracts_initializer_section_and_image_base(self):
        sections, base = parse_sections(make_macho())
        self.assertEqual(base, 0x1000)
        self.assertEqual(sections[0]["name"], "__mod_init_func")
        self.assertEqual(sections[0]["address"], 0x1000)

    def test_rejects_non_arm64_image(self):
        data = bytearray(make_macho())
        struct.pack_into("<i", data, 4, 0x01000007)
        with self.assertRaisesRegex(ValueError, "arm64"):
            parse_sections(bytes(data))


if __name__ == "__main__":
    unittest.main()
