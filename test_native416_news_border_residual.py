import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_news_border_residual as m


class TestIndependentLayers(unittest.TestCase):
    def test_interior_does_not_wrap(self):
        mask = np.ones((7, 7), bool)
        mask[3, 3] = False
        keep = m.interior(mask.ravel(), 7, 1).reshape(7, 7)
        self.assertEqual(keep.sum(), 16)
        self.assertFalse(keep[2:5, 2:5].any())
        self.assertFalse(keep[:, -1].any())
        with self.assertRaises(ValueError):
            m.interior(mask.ravel(), 5)

    def test_compare_to_max_of_all_possible_border_phases(self):
        frames = np.array([[0, 60, 33], [255, 44, 32]], np.uint8)
        border = np.array([[255, 24, 0], [1, 28, 0]], np.uint8)
        low, high = m.upper_residual(frames, border.max(0))
        self.assertEqual(low.tolist(), [2, 1])  # 32 exceeds 16, not the strict >32 test.
        self.assertEqual(high.tolist(), [1, 0])

    def test_alternative_is_not_assumed_true(self):
        a = np.array([3, 255], np.uint8)
        b = np.array([255, 1], np.uint8)
        actual = np.stack((a, b, a))
        ticks = [(0, "X", a, b, True), (1, "Y", a, b, True), (2, "X", a, a, False)]
        self.assertEqual(list(m.measured_ticks(actual, ticks)), [("X", 0, 506), ("Y", 506, 0)])
