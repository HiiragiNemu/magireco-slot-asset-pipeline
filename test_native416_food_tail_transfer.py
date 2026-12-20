import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_food_tail_transfer as ar


class Transfer(unittest.TestCase):
    def test_exact_page_and_small_overrun(self):
        page = dict(sample=100, audio_samples=1510, end=1, chapter_end=2)
        self.assertEqual(ar.overlap(1610, page), 10)
        page["end"] = 2
        self.assertEqual(ar.overlap(1610, page), 0)
        with self.assertRaises(ValueError):
            ar.overlap(1611, page)

    def test_adjacent_edits_preserve_unaffected_samples(self):
        old = np.zeros((500, 2), "<f4")
        suffix = np.ones((ar.LEN, 2), "<f4")
        edited = ar.overlay(old, {5: suffix, 5+ar.LEN: suffix})
        self.assertFalse(old.any())
        self.assertEqual(int(edited.sum()), 4*ar.LEN)
        self.assertFalse(edited[:5].any())
        self.assertFalse(edited[5+2*ar.LEN:].any())

    def test_collision_and_invalid_range(self):
        old = np.zeros((500, 2), "<f4")
        s = np.ones((ar.LEN, 2), "<f4")
        for edits in ({}, {0: s, ar.LEN-1: s}, {-1: s}, {262: s}, {10: s[:-1]}, {2: s*0}):
            with self.assertRaises(ValueError):
                ar.overlay(old, edits)

    def test_residual_not_only_amplitude(self):
        ref = np.array([1., -1.])
        self.assertEqual(ar.projection(ref, ref), (1., 0.))
        self.assertEqual(ar.projection(ref+1., ref), (1., 1.))
        with self.assertRaises(ValueError):
            ar.projection(ref, ref*0)


if __name__ == "__main__":
    unittest.main()
