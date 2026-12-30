import struct
import unittest

from scripts.patch_load_dylib import add_load_command, inspect

def synthetic_arm64_macho():
    # One __TEXT segment with a section at 0x4000, leaving room after load commands.
    section = bytearray(80)
    section[0:6] = b"__text"
    section[16:22] = b"__TEXT"
    struct.pack_into("<Q", section, 40, 0x100)
    struct.pack_into("<I", section, 48, 0x4000)
    segment = struct.pack("<II16sQQQQiiII", 0x19, 72 + 80, b"__TEXT",
                          0x100000000, 0x4000, 0, 0x4000, 7, 5, 1, 0) + section
    rpath_string = b"@executable_path/Frameworks\\0"
    rpath_size = (12 + len(rpath_string) + 7) & ~7
    rpath = struct.pack("<III", 0x8000001C, rpath_size, 12) + rpath_string
    rpath += b"\\0" * (rpath_size - len(rpath))
    commands = segment + rpath
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 2,
                         len(commands), 0, 0)
    return header + commands + b"\\0" * (0x4000 - 32 - len(commands)) + b"X" * 64

class LoadDylibPatchTests(unittest.TestCase):
    def test_adds_load_command_without_moving_sections(self):
        original = synthetic_arm64_macho()
        before = inspect(original)
        install = "@loader_path/Frameworks/e/ChatGPTInputDiagnostics.dylib"
        patched, after = add_load_command(original, install)
        self.assertEqual(after["ncmds"], before["ncmds"] + 1)
        self.assertEqual(after["first_section_offset"], before["first_section_offset"])
        self.assertIn(install, after["dylibs"])
        self.assertEqual(len(original), len(patched))

    def test_rejects_duplicate(self):
        install = "@loader_path/Frameworks/e/ChatGPTInputDiagnostics.dylib"
        patched, _ = add_load_command(synthetic_arm64_macho(), install)
        with self.assertRaisesRegex(ValueError, "already exists"):
            add_load_command(patched, install)

    def test_rejects_wrong_install_name(self):
        with self.assertRaisesRegex(ValueError, "@loader_path"):
            add_load_command(synthetic_arm64_macho(), "@rpath/Bad.dylib")

if __name__ == "__main__":
    unittest.main()
