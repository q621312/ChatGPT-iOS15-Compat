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

def macho_with_load(path, command=0x0C):
    name = path.encode() + b"\0"
    size = (24 + len(name) + 7) & ~7
    payload = bytearray(size)
    struct.pack_into("<IIIIII", payload, 0, command, size, 24, 0, 0, 0)
    payload[24:24 + len(name)] = name
    header = bytearray(32 + size)
    struct.pack_into("<IiiIIIII", header, 0, mod.MH_MAGIC_64, 0x0100000C, 0, 2, 1, size, 0, 0)
    header[32:] = payload
    return header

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

    def test_reads_macho_dylib_load_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "binary"
            path.write_bytes(macho_with_load("@loader_path/Frameworks/EncoreApps16.dylib"))
            loads, rpaths = mod.macho_loads(path)
        self.assertEqual(loads, [(False, "@loader_path/Frameworks/EncoreApps16.dylib")])
        self.assertEqual(rpaths, [])

    def test_resolves_local_and_system_load_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "Gemini.app"
            (app / "Frameworks").mkdir(parents=True)
            (app / "Frameworks" / "EncoreApps16.dylib").write_bytes(b"stub")
            binary = app / "Gemini"
            binary.write_bytes(b"stub")
            local = mod.resolve_load_path(
                "@loader_path/Frameworks/EncoreApps16.dylib", binary, app, [], set()
            )
            system = mod.resolve_load_path(
                "/usr/lib/libSystem.B.dylib", binary, app, [], {"/usr/lib/libSystem.B.dylib"}
            )
            missing = mod.resolve_load_path(
                "/usr/lib/libNotPresent.dylib", binary, app, [], set()
            )
        self.assertEqual(local, "bundle")
        self.assertEqual(system, "system")
        self.assertIsNone(missing)

    def test_reads_install_names_from_tbd(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "libSystem.tbd").write_text(
                "tbd-version: 4\ninstall-name: '/usr/lib/libSystem.B.dylib'\n"
            )
            self.assertEqual(
                mod.system_install_names(root), {"/usr/lib/libSystem.B.dylib"}
            )

    def test_ios15_metal_version_ceiling(self):
        self.assertTrue(mod.metal_version_supported((2, 4), (2, 4)))
        self.assertTrue(mod.metal_version_supported((2, 3), (2, 4)))
        self.assertFalse(mod.metal_version_supported((2, 5), (3, 0)))
        self.assertFalse(mod.metal_version_supported((2, 4), (3, 0)))

    def test_converts_loctable_to_older_strings_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "Gemini.app"
            resources = app / "Resources"
            resources.mkdir(parents=True)
            table = resources / "Localizable.loctable"
            source = {
                "en": {
                    "hello": "Hello",
                    "count": {
                        "NSStringLocalizedFormatKey": "%#@count@",
                        "count": {"NSStringPluralRuleType": "cardinal", "one": "one", "other": "many"},
                    },
                },
                "LocProvenance": {"version": "test"},
            }
            table.write_bytes(mod.plistlib.dumps(source, fmt=mod.plistlib.FMT_BINARY))
            created = mod.write_older_texts(app)
            strings = app / "Resources/en.lproj/Localizable.strings"
            stringsdict = app / "Resources/en.lproj/Localizable.stringsdict"
            self.assertIn("Resources/en.lproj/Localizable.strings", created)
            self.assertEqual(mod.plistlib.loads(strings.read_bytes()), {"hello": "Hello"})
            self.assertIn("count", mod.plistlib.loads(stringsdict.read_bytes()))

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
