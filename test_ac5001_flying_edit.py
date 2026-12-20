import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac5001_flying_edit as f


class FlyingEditTests(unittest.TestCase):
    def test_crop_uses_true_pixel_centers_and_not_a_stretched_full_screen(self):
        xs = f.centers(416, 128, 1024, 1280, 512)
        ys = f.centers(232, 0, 576, 1024, 416)
        self.assertEqual((xs[0], xs[-1], ys[0], ys[-1]), (51, 460, 0, 233))
        # On a boundary between texels, floor selects the right one (six exact ties).
        np.testing.assert_equal(xs+xs[::-1], 511+(np.arange(416) % 65 == 45))
        self.assertEqual(len(set(xs)), 410)
        self.assertEqual(len(set(ys)), 232)
        with self.assertRaisesRegex(ValueError, "rectangle"):
            f.centers(232, 0, 1025, 1024, 416)

    def test_equal_group_count_does_not_hide_regrouping(self):
        spans = f.partitions(["abd", "acd", "ace"])
        self.assertEqual(spans, [(0, 1, ((0, 1, 2),)), (1, 2, ((0,), (1, 2))),
                                 (2, 3, ((0, 1), (2,)))])
        for bad in ([], [""], ["a", "bc"]):
            with self.assertRaisesRegex(ValueError, "ragged clock"):
                f.partitions(bad)

    def test_cartesian_combinations_rebuild_from_exact_timed_differences(self):
        stamps = [list(s) for s in ["a12defde", "a13defde", "a42defde", "a43defde"]]
        _, pieces, timeline, index = f.compact(stamps, 3, 6)
        self.assertEqual(timeline, [(0, i) for i in range(6)]+[(1, 2), (2, 1)])
        self.assertEqual([x["row"] for x in pieces], [1, 2])
        self.assertEqual(index[3].tolist(), [0, 7, 6, 3, 4, 5, 3, 4])

    def test_two_contiguous_donor_ranges_coalesce_but_time_is_not_discarded(self):
        _, pieces, timeline, _ = f.compact([list(x) for x in ["aabccdc", "bbcccdc", "abcccdc"]], 4, 6)
        self.assertEqual(pieces[0], dict(row=1, first=0, end=3, offset=6))
        self.assertEqual(timeline[:2], [(0, 0), (0, 1)])

    def test_no_blind_loop_removal(self):
        for clocks, start, stop, why in [
            (["abcbc", "abcbc"], 1, 2, "unproved repeat"),
            (["abcbx"], 1, 3, "unproved repeat"),
            (["aaa"], -1, 2, "unproved repeat"),
            (["abcbc", "axyxy"], 1, 3, "variant in loop"),
        ]:
            with self.assertRaisesRegex(ValueError, why):
                f.compact([list(x) for x in clocks], start, stop)
