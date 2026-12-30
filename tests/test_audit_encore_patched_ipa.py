import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from audit_encore_patched_ipa import (
    LC_BUILD_VERSION, LC_LOAD_DYLIB, LC_LOAD_WEAK_DYLIB, LC_RPATH, parse_macho,
)


def command(cmd, payload):
    size = 8 + len(payload)
    return struct.pack('<II', cmd, size) + payload


def dylib_command(cmd, name):
    raw = name.encode() + b'\0'
    nameoff = 24
    payload = struct.pack('<IIII', nameoff, 0, 0, 0) + raw
    return command(cmd, payload)


def rpath_command(path):
    raw = path.encode() + b'\0'
    payload = struct.pack('<I', 12) + raw
    return command(LC_RPATH, payload)


def build_version_command(minimum, sdk, platform=2):
    def packed(v):
        a, b, c = v
        return (a << 16) | (b << 8) | c
    payload = struct.pack('<IIII', platform, packed(minimum), packed(sdk), 0)
    return command(LC_BUILD_VERSION, payload)


def macho(commands):
    body = b''.join(commands)
    header = struct.pack('<IiiIIIII', 0xFEEDFACF, 0x0100000C, 0, 2,
                         len(commands), len(body), 0, 0)
    return header + body


class EncorePatchedIPAAuditTests(unittest.TestCase):
    def test_reports_strong_and_weak_dylib_edges(self):
        data = macho([
            dylib_command(LC_LOAD_DYLIB, '@loader_path/Frameworks/e/EncoreApps16.dylib'),
            dylib_command(LC_LOAD_WEAK_DYLIB, '@loader_path/Frameworks/e/libswiftObservation.dylib'),
        ])
        result = parse_macho(data)
        self.assertEqual([x['kind'] for x in result['dependencies']], ['strong', 'weak'])
        self.assertIn('EncoreApps16.dylib', result['dependencies'][0]['name'])

    def test_reports_build_minimum_and_rpath(self):
        data = macho([
            build_version_command((18, 0, 0), (27, 2, 0)),
            rpath_command('@executable_path/Frameworks'),
        ])
        result = parse_macho(data)
        self.assertEqual(result['min_os_commands'][0]['minimum'], '18.0.0')
        self.assertEqual(result['rpaths'], ['@executable_path/Frameworks'])

    def test_rejects_truncated_load_command(self):
        header = struct.pack('<IiiIIIII', 0xFEEDFACF, 0x0100000C, 0, 2, 1, 8, 0, 0)
        with self.assertRaises(ValueError):
            parse_macho(header + struct.pack('<II', LC_LOAD_DYLIB, 0))


if __name__ == '__main__':
    unittest.main()
