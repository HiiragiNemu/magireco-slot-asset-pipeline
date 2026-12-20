import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac0404_picture_evidence as p


class FamilyPictureEvidence(unittest.TestCase):
    def test_exact_rgb_delta_at_transparent_half_and_full_alpha(self):
        black = np.zeros((1, 3, 3), np.uint8)
        row = np.array([[0, 128, 255]], np.uint8)
        white = np.full_like(black, 255)
        m = p.differences(black, white, row)
        self.assertEqual((m["active"], m["changed"], m["delta_sum"], m["max_delta"]), (2, 2, 1149, 255))
        self.assertEqual(p.differences(black, black, row)["changed"], 0)

    def test_frame_coverage_includes_boundaries(self):
        row = dict(identity="a", role="BODY", first="5", end="8", default_skip="False",
                   positions="4", runs="[[0,3,0],[3,4,0]]")
        self.assertEqual(p.active([row], "BODY", 4), [("a", i) for i in [0, 1, 2, 0]])
        with self.assertRaisesRegex(ValueError, "overrun"):
            p.active([row | {"runs": "[[0,4,0]]"}], "BODY", 4)
        with self.assertRaisesRegex(ValueError, "gap"):
            p.active([row], "BODY", 5)
        with self.assertRaisesRegex(ValueError, "two active"):
            p.active([row, row], "BODY", 4)
        with self.assertRaisesRegex(ValueError, "placeholder"):
            p.active([row | {"default_skip": "True"}], "BODY", 4)

    def test_maximal_matches_on_both_edges(self):
        a = list("abcdefghijkl")
        self.assertFalse(p.repeated("A", "B", a, a[:-1]))
        self.assertEqual(p.repeated("A", "B", a, a)[0]["frames"], 12)
        for left, right in ((a+["Y"], ["X"]+a), (["X"]+a, a+["Y"])):
            pair, = p.repeated("A", "B", left, right)
            self.assertEqual((pair["first"], pair["other"], pair["frames"]),
                             (left.index("a"), right.index("a"), 12))
