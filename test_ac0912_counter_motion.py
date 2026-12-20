"""Counter keyframe tests use synthetic numbers only."""
import struct
import unittest

from tools.frida_runtime_probe import audit_ac0912_counter_motion as m


class CounterMotion(unittest.TestCase):
    def track(self, flags=2, mask=1, key=0, divisor=10, start=5):
        data = struct.pack("<iHHii4h", start, divisor, flags, key, 2, -15, 20, -35, 0)
        if mask == 3:
            data += struct.pack("<4h", 37, 39, 41, 0)
        t, end = m.read_track(data, 0, (m.ROOT, 3, 2, 1, mask, 4))
        self.assertEqual(end, len(data))
        return t

    def test_clamp_and_frame_zero(self):
        track = self.track()
        expected = [(40, 50), (-1.5, 50), (-1.5, 50), (2, 50), (-3.5, 50), (-3.5, 50)]
        self.assertEqual([m.sample(track, i, (40, 50)) for i in [0, 1, 5, 6, 7, 239]], expected)
        for i in (-1, 240, 1.5, False):
            with self.assertRaises(ValueError):
                m.sample(track, i, (0, 0))

    def test_shared_and_independent_axes(self):
        self.assertEqual(m.sample(self.track(6), 7, (0, 50)), (-3.5, -3.5))
        self.assertEqual(m.sample(self.track(2, 3), 7, (0, 50)), (-3.5, 4.1))

    def test_unsupported_encodings(self):
        for args in (dict(flags=0), dict(flags=6, mask=3), dict(mask=2),
                     dict(key=2), dict(divisor=0), dict(start=238)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.track(**args)

    def test_bad_padding_truncation(self):
        for raw in (bytes(6), bytes(6)+b"\x01\x00"):
            with self.assertRaises(ValueError):
                m.read_axis(raw, 0, 3)
