"""No original game data or external decoder required for these checks."""
import unittest
from unittest.mock import patch
from tools.frida_runtime_probe import audit_ac0912_counter_identity as m


class StreamIdentity(unittest.TestCase):
    header = bytes.fromhex("000001b31201401500")

    def test_bad_fps_and_canvas(self):
        m.validate_header(self.header)
        for data in (b"", self.header[:7]+b"\x14\0", self.header[:4]+b"\0"*5):
            with self.assertRaises(ValueError):
                m.validate_header(data)

    def decode(self, alpha):
        with patch.object(m, "AREA", 2), patch.object(m.src, "decode", side_effect=[bytes(360), alpha]):
            return m.audit_decode({k: self.header for k in (b"@SFV", b"@ALP")})

    def test_truncation_or_one_flat_plane(self):
        with self.assertRaisesRegex(ValueError, "length"):
            self.decode(bytes(239))
        with self.assertRaisesRegex(ValueError, "flat alpha"):
            self.decode(bytes([0, 255])*119+b"\0\0")

    def test_alpha_is_part_of_identity(self):
        a, aset = self.decode(bytes([0, 255])*120)
        b, bset = self.decode(bytes([255, 0])*120)
        self.assertEqual(a["yuv420p_sha256"], b["yuv420p_sha256"])
        self.assertNotEqual(a["pair_sha256"], b["pair_sha256"])
        self.assertEqual(a["frame_pairs"], 1)
        self.assertFalse(aset & bset)
