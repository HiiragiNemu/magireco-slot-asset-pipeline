import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac0404_history_screen as p


class PointCallScreen(unittest.TestCase):
    def setUp(self):
        self.ref = np.random.default_rng(42).standard_normal(p.N)
        self.template = {"ref": self.ref.astype("<f8").tobytes()}

    def test_seek_final_window_and_boundary_spanning_signal(self):
        for pos in (0, 2192, 2193, 5601):
            signal = np.r_[np.zeros(pos), -.003*self.ref]
            self.assertEqual(p.find(signal, self.template, n=8192)["ref"], (-1., pos*8))

    def test_silence_and_short_track(self):
        self.assertEqual(p.find(np.zeros(p.N), self.template)["ref"], (0., 0))
        with self.assertRaisesRegex(ValueError, "size"):
            p.find(self.ref[:-1], self.template)
        with self.assertRaisesRegex(ValueError, "size"):
            p.find(self.ref, {"ref": b"short"})
        with self.assertRaisesRegex(ValueError, "invalid"):
            p.find(np.r_[self.ref, np.nan], self.template)

    def test_does_not_wrap_the_last_window(self):
        self.assertLess(abs(p.find(np.roll(self.ref, 100), self.template)["ref"][0]), .1)
