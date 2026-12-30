import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_encore_runtime_bootstrap import parse_macho, version_tuple


def section(name, seg, addr, size, offset, flags):
    return struct.pack("<16s16sQQIIIIIIII", name.encode().ljust(16, b"\\0"),
        seg.encode().ljust(16, b"\\0"), addr, size, offset, 0, 0, 0, flags, 0, 0, 0)


def fixture():
    init = struct.pack("<I", 0x4228)
    names = b"inlinePredictionType\\0setInlinePredictionType:\\0"
    seg_size = 72 + 2 * 80
    seg = struct.pack("<II16sQQQQiiII", 0x19, seg_size, b"__TEXT".ljust(16, b"\\0"),
        0, 0x1000, 0, 0x1000, 7, 5, 2, 0)
    seg += section("__init_offsets", "__TEXT", 0x1000, len(init), 0x200, 0x16)
    seg += section("__objc_methname", "__TEXT", 0x1004, len(names), 0x204, 0x2)
    symoff, stroff = 0x240, 0x250
    strings = b"\\0_activate\\0"
    sym = struct.pack("<IBBHQ", 1, 0x0f, 1, 0, 0x4228)
    symcmd = struct.pack("<IIIIII", 0x2, 24, symoff, 1, stroff, len(strings))
    commands = seg + symcmd
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 6, 2, len(commands), 0, 0)
    data = bytearray(0x250 + len(strings))
    data[:32] = header
    data[32:32 + len(commands)] = commands
    data[0x200:0x204] = init
    data[0x204:0x204 + len(names)] = names
    data[symoff:symoff + 16] = sym
    data[stroff:stroff + len(strings)] = strings
    return bytes(data)


class RuntimeBootstrapAuditTests(unittest.TestCase):
    def test_resolves_initializer_symbol_and_selector_names(self):
        result = parse_macho(fixture())
        self.assertEqual(result["initializers"][0]["symbols"], ["_activate"])
        self.assertIn("inlinePredictionType", result["strings"]["__objc_methname"])
        self.assertIn("setInlinePredictionType:", result["strings"]["__objc_methname"])

    def test_version_tuple_and_missing_components(self):
        self.assertEqual(version_tuple("16.2"), (16, 2, 0))
        self.assertEqual(version_tuple("26.0.1"), (26, 0, 1))
        self.assertEqual(version_tuple("bad"), (0, 0, 0))

    def test_rejects_truncated_header(self):
        with self.assertRaises(ValueError):
            parse_macho(b"\\xcf\\xfa\\xed\\xfe")


if __name__ == "__main__":
    unittest.main()
