import unittest

import numpy as np

from tools.frida_runtime_probe import repair_native416_held_audio_eos as a


class HeldMixEOS(unittest.TestCase):
    def test_exact_tail_coexists_with_existing_signal(self):
        x = np.zeros((228, 2), "<f4")
        x[-128:, 1] = 0.00052
        self.assertEqual(a.extent(x, 500, 600, 728, -128, "VOICE"), ("RESTORE_SIGNAL", 728))
        self.assertEqual(a.extent(x, 500, 728, 728, -128, "VOICE"), ("FULL", 728))
        with self.assertRaisesRegex(ValueError, "crosses"):
            a.extent(x, 500, 600, 727, -128, "VOICE")

    def test_deliberate_trim_is_not_decoder_damage(self):
        x = np.zeros((228, 2), "<f4")
        self.assertEqual(a.extent(x, 0, 100, 228, -128, "SE"), ("RESTORE_ZERO", 228))
        self.assertEqual(a.extent(x, 0, 100, 100, 0, "SE"), ("ZERO_SUFFIX", 100))
        with self.assertRaises(ValueError):
            a.extent(x, 0, 100, 228, 0, "VOICE")
        x[-1, 0] = 1e-12
        with self.assertRaises(ValueError):
            a.extent(x, 0, 100, 228, 0, "SE")
        with self.assertRaises(ValueError):
            a.extent(x, 0, 99, 228, -128, "SE")

    def test_unrelated_bit_and_duplicate_ranges_rejected(self):
        a0 = np.zeros((256, 2), "<f4")
        a1 = a0.copy()
        a1[1:129, 1] = 0.125
        r = [dict(action="RESTORE_SIGNAL", old_end=1, end=129)]
        self.assertEqual(a.diff_regions(a0, a1, r), (128, 0.125))
        with self.assertRaisesRegex(ValueError, "overlapping"):
            a.diff_regions(a0, a1, r+r)
        a1[0, 1] = -0.0
        with self.assertRaisesRegex(ValueError, "unbound"):
            a.diff_regions(a0, a1, r)
