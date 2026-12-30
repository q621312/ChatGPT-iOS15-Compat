import struct
import unittest

from scripts.audit_ipa_machos import ARM64, fat_arm64_slices


def thin_arm64(subtype=0):
    return struct.pack("<IiiIIIII", 0xFEEDFACF, ARM64, subtype, 2, 0, 0, 0, 0)


class FatMachOSelectionTests(unittest.TestCase):
    def test_selects_arm64_from_big_endian_fat32_container(self):
        arm = thin_arm64(2)
        x86 = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x01000007, 3, 2, 0, 0, 0, 0)
        offset_arm = 8 + 2 * 20
        offset_x86 = offset_arm + len(arm)
        header = struct.pack(">II", 0xCAFEBABE, 2)
        arch_arm = struct.pack(">iiIII", ARM64, 2, offset_arm, len(arm), 0)
        arch_x86 = struct.pack(">iiIII", 0x01000007, 3, offset_x86, len(x86), 0)
        fat = header + arch_arm + arch_x86 + arm + x86

        rows = fat_arm64_slices(fat)
        self.assertEqual(len(rows), 1)
        subtype, image, label = rows[0]
        self.assertEqual(subtype, 2)
        self.assertEqual(image, arm)
        self.assertEqual(label, "fat-slice-0")

    def test_selects_arm64_from_little_endian_fat64_container(self):
        arm = thin_arm64(0)
        offset = 8 + 32
        header = struct.pack("<II", 0xCAFEBABF, 1)
        arch = struct.pack("<iiQQII", ARM64, 0, offset, len(arm), 0, 0)
        fat = header + arch + arm

        rows = fat_arm64_slices(fat)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], arm)

    def test_rejects_out_of_bounds_fat_slice(self):
        header = struct.pack(">II", 0xCAFEBABE, 1)
        arch = struct.pack(">iiIII", ARM64, 0, 4096, 128, 0)
        with self.assertRaisesRegex(ValueError, "exceeds container bounds"):
            fat_arm64_slices(header + arch)

    def test_non_arm64_fat_container_returns_no_arm64_slices(self):
        x86 = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x01000007, 3, 2, 0, 0, 0, 0)
        offset = 8 + 20
        header = struct.pack(">II", 0xCAFEBABE, 1)
        arch = struct.pack(">iiIII", 0x01000007, 3, offset, len(x86), 0)
        self.assertEqual(fat_arm64_slices(header + arch + x86), [])


if __name__ == "__main__":
    unittest.main()
