import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_subtitle_edges as screen


class SubtitleEdgeScreen(unittest.TestCase):
    def test_exact_threshold_endpoints_and_polarities(self):
        ref = np.full((6, 80, 416), 128, np.uint8)
        pair = ref.copy()
        pair[:2, 60:65, :9] = 64
        pair[2, 60:65, :9] = 65
        pair[3, 60:65, -9:] = 192
        pair[4:, -5:, 55:64] = 255
        row, events = screen.summarize(dict(group="28", frames=6), "ja", screen.analyze(ref, pair))
        self.assertEqual([(z["frames"], z["run_frames"]) for z in events], [(6, 2), (6, 1), (6, 2)])
        self.assertEqual(row["active"], 5)
        self.assertEqual((row["side"], row["floor"]), (3, 2))
        self.assertEqual([(z["side"], z["first"], z["end"]) for z in events],
                         [("left", 0, 2), ("right", 3, 4), ("floor", 4, 6)])

    def test_scene_difference_guard_and_small_residuals(self):
        ref = np.full((3, 80, 416), 110, np.uint8)
        test = ref.copy()
        test[0, 0] = 230
        test[1, 0:44, 0] = 0
        test[2] = 108
        m = screen.bands(screen.analyze(ref, test))
        self.assertTrue(m["guard"][0])
        self.assertFalse(m["side"].any())
        self.assertEqual(m["active"].tolist(), [True, False, False])
        self.assertFalse(screen.intervals(m["side"]))

    def test_no_shape_broadcasting(self):
        y = np.zeros((3, 80, 416), np.uint8)
        for test in (y[:1], y[:, :-1], y.astype(float)):
            with self.assertRaisesRegex(ValueError, "wrong comparison"):
                screen.analyze(y, test)
