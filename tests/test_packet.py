import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import flux_display as f  # noqa: E402


class PacketTests(unittest.TestCase):
    def test_reference_packets(self):
        # Known-good packets from the reverse-engineered protocol
        self.assertEqual(list(f.build_packet(24.0, 16.0)),
                         [85, 170, 1, 1, 6, 2, 4, 0, 1, 6, 0, 20])
        self.assertEqual(list(f.build_packet(24.0, None)),
                         [85, 170, 1, 1, 6, 2, 4, 0, 238, 238, 238, 215])

    def test_digits(self):
        self.assertEqual(f.encode_temp(57.125), (5, 7, 1))
        self.assertEqual(f.encode_temp(9.96), (1, 0, 0))   # rounds to 10.0
        self.assertEqual(f.encode_temp(0.0), (0, 0, 0))

    def test_clamping(self):
        self.assertEqual(f.encode_temp(105.0), (9, 9, 9))
        self.assertEqual(f.encode_temp(-5.0), (0, 0, 0))

    def test_no_value(self):
        self.assertEqual(f.encode_temp(None), (0xEE, 0xEE, 0xEE))

    def test_label_matching(self):
        self.assertEqual(f._norm("Package id 0"), f._norm("package_id_0"))


if __name__ == "__main__":
    unittest.main()
