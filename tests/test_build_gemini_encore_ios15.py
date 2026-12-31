import importlib.util
import struct
import tempfile
import unittest
from pathlib import Path
import zipfile

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_gemini_encore_ios15.py"
spec = importlib.util.spec_from_file_location("build_gemini_encore_ios15", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

def macho_with_command(command, command_size, payload=b""):
    data = bytearray(32 + command_size)
    struct.pack_into("<IiiIIIII", data, 0, mod.MH_MAGIC_64, 0x0100000C, 0, 2, 1, command_size, 0, 0)
    data[32:32 + len(payload)] = payload
    return data

class GeminiEncorePackagingTests(unittest.TestCase):
    def test_minimum_os_reads_ios_build_version(self):
        payload = struct.pack("<IIIIII", mod.LC_BUILD_VERSION, 24, 2, 0x000F0600, 0x00100000, 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "binary"
            path.write_bytes(macho_with_command(mod.LC_BUILD_VERSION, 24, payload))
            self.assertEqual(mod.minimum_os(path), 0x000F0600)

    def test_rejects_encrypted_macho(self):
        payload = struct.pack("<IIIIII", mod.LC_ENCRYPTION_INFO_64, 24, 0, 0, 1, 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "encrypted"
            path.write_bytes(macho_with_command(mod.LC_ENCRYPTION_INFO_64, 24, payload))
            with self.assertRaisesRegex(ValueError, "remains encrypted"):
                mod.minimum_os(path)

    def test_rejects_non_arm64(self):
        payload = struct.pack("<IIIIII", mod.LC_BUILD_VERSION, 24, 2, 0x000F0600, 0x00100000, 0)
        data = macho_with_command(mod.LC_BUILD_VERSION, 24, payload)
        struct.pack_into("<I", data, 4, 0x01000007)  # x86_64
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x86"
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "not arm64"):
                mod.minimum_os(path)

    def test_rejects_path_traversal_in_ipa(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ipa = root / "bad.ipa"
            with zipfile.ZipFile(ipa, "w") as archive:
                archive.writestr("../outside.txt", "bad")
            with self.assertRaisesRegex(ValueError, "Unsafe path"):
                mod.safe_extract(ipa, root / "extract")

if __name__ == "__main__":
    unittest.main()
