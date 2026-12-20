import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_news_visibility_bounds as audit


class NewsVisibilityBounds(unittest.TestCase):
    def test_strict_opacity_on_every_frame(self):
        clear, solid = audit.masks(np.array([[0, 0, 254, 255, 255], [0, 1, 255, 0, 255]], np.uint8))
        self.assertEqual(clear.tolist(), [True, False, False, False, False])
        self.assertEqual(solid.tolist(), [False, False, False, False, True])
        with self.assertRaises(ValueError):
            audit.masks(np.empty((0, 5), np.uint8))

    def test_absolute_change_without_unsigned_wrap_or_outside_mask(self):
        y = np.array([[0, 230, 15], [253, 229, 15]], np.uint8)
        m = np.array([False, True, True])
        self.assertEqual(audit.difference(y, 0, 1, m), (1, 1))
        for bad in (np.zeros_like(m), m[:1], m.astype(int)):
            with self.assertRaises(ValueError):
                audit.difference(y, 0, 1, bad)

    def test_options_are_a_union_not_a_chain(self):
        lengths = [130, 510, 160, 170]
        self.assertEqual(audit.exposure(625, 99, lengths, False)["outside"], 115)
        self.assertEqual(audit.exposure(625, 99, lengths, True)["outside"], 16)
        self.assertEqual(audit.exposure(625, 99, [100]*4, True)["visited"], 199)
        for gap in (4, 36):
            self.assertEqual(audit.exposure(625, 115+gap, lengths, True),
                             dict(visited=625, outside=0, beyond_eof=gap))
        with self.assertRaises(ValueError):
            audit.exposure(625, 99, [], True)


if __name__ == "__main__":
    unittest.main()
