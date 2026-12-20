import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_news_phase_controls as ctrl


class NewsControls(unittest.TestCase):
    def test_signed_and_strict_threshold(self):
        y = np.array([[0, 0, 0], [255, 32, 0], [3, 33, 99]], np.uint8)
        self.assertEqual(ctrl.score(y, (0, 1, 2)), [1, 2, 2])
        for bad in ((-1, 1, 2), (0, 2, 2), (0, 2, 1), (0, 1, 3)):
            with self.assertRaises(ValueError):
                ctrl.score(y, bad)

    def test_loop_residue_not_absolute(self):
        self.assertEqual([ctrl.end_index(n, 28, 30) for n in (99, 119, 151, 181)], [10, 0, 2, 2])
        for bad in ((28, 28, 30), (100, 28, 0)):
            with self.assertRaises(ValueError):
                ctrl.end_index(*bad)

    def test_later_alias_invalidates_anchor(self):
        y = np.array([[255], [3], [3]], np.uint8)
        self.assertEqual(ctrl.nearest(y, 1), (2, 0))
        self.assertEqual(ctrl.nearest(y, 0), (1, 252))

    def test_separation_holds_for_three_frames(self):
        records = [dict(local=i, min_solid=n, clear_distance=2)
                   for i, n in enumerate((8, 40, 4, 9, 9, 9))]
        self.assertEqual(ctrl.choose(records), (4, 9, 2))
        records[4]["clear_distance"] = 0
        self.assertEqual(ctrl.choose(records), (1, 4, 2))
        records[2]["min_solid"] = 0
        with self.assertRaises(ValueError):
            ctrl.choose(records)
        with self.assertRaises(ValueError):
            ctrl.choose(records[1:])


if __name__ == "__main__":
    unittest.main()
