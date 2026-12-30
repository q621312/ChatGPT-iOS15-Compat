import unittest
from scripts.build_stub_callsite_inventory import decode_bl_target

class BranchDecodeTests(unittest.TestCase):
    def test_bl_forward_zero(self):
        self.assertEqual(decode_bl_target(0x94000000, 0x1000), 0x1000)
    def test_bl_forward(self):
        self.assertEqual(decode_bl_target(0x94000002, 0x1000), 0x1008)
    def test_bl_backward(self):
        self.assertEqual(decode_bl_target(0x97FFFFFF, 0x1000), 0x0FFC)
    def test_non_bl_is_ignored(self):
        self.assertIsNone(decode_bl_target(0x14000000, 0x1000))
        self.assertIsNone(decode_bl_target(0xD63F0000, 0x1000))
if __name__ == "__main__":
    unittest.main()
