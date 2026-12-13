import unittest
from itertools import combinations

import numpy as np

from tools.frida_runtime_probe import audit_ac4901_shutter_context as audit


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.host = dict(owning_gdp_layer_index=5, persistent_last_key=True, scene_start_frame=0,
                         active_event_start_frame=0, scene_end_frame_inclusive=122, scene_loop_frame=60,
                         motion_key_raw_flags=[0, 3, 1], motion_key_raw_floats=[0, 122, 0, 122, 0, 122, -1],
                         active_event_end_frame_inclusive=119, scheduled_movie_frame_occurrences=120)
        self.mask = np.tile(np.array([[0, 0, 128, 255]], dtype=np.uint8), (5, 1, 1))
        self.empty = np.zeros((*self.mask.shape, 3), dtype=np.uint8)

    def test_source_clock_is_not_scene_tick(self):
        seq = audit.hypotheses(self.host, 40, 13)
        self.assertEqual(seq["FREEZE"], (40, [59]*5))
        self.assertEqual(seq["ADVANCE"], (40, [60, 61, 62, 0, 1]))
        self.assertEqual(seq["ONE_TICK_LATER"], (40, [61, 62, 0, 1, 2]))
        self.assertEqual(seq["RESTART_HOST"], (13, list(range(5))))
        self.assertEqual(seq["REWIND_LP"], (40, list(range(5))))

    def test_do_not_assume_continuation_after_host_change(self):
        for k, v in (("scene_loop_frame", 61), ("active_event_end_frame_inclusive", 122),
                     ("persistent_last_key", False), ("owning_gdp_layer_index", 11)):
            with self.assertRaises(ValueError):
                audit.hypotheses(dict(self.host, **{k: v}), 40, 13)

    def test_clear_pixels_and_uint8_wrap(self):
        top = self.empty, self.mask
        white = audit.paint(top, self.empty+255)
        q = audit.contrast(self.empty, white, self.mask)
        self.assertEqual(q["changed"], [3]*5)
        self.assertEqual(q["open_delta16"], [2]*5)
        self.assertFalse(q["exact_tie"])
        white[1, 0, 3, 0] = 1
        with self.assertRaises(ValueError):
            audit.contrast(white, self.empty, self.mask)

    def test_no_misclassification_of_partial_alpha(self):
        altered = self.empty.copy()
        altered[:, :, 2] = 255
        both = audit.paint((self.empty, self.mask), altered)
        q = audit.contrast(both, self.empty, self.mask)
        self.assertFalse(q["exact_tie"])
        self.assertEqual(q["best_tick"], "")
        self.assertTrue(audit.contrast(both, both, self.mask)["exact_tie"])

    def test_observation_windows_must_cover_every_pair(self):
        routes = [dict(row="r", event="a", next="b")]
        contrasts = [dict(row="r", left=l, right=r, open_delta16=[5, 0, 6, 0, 0])
                     for l, r in combinations(audit.MODELS, 2)]
        contrasts[0].update(open_delta16=[0, 3, 0, 20, 0])
        result, = audit.anchors(routes, contrasts)
        self.assertEqual(result["fewest_ticks"], [2, 3])
        contrasts[1].update(open_delta16=[0]*5)
        self.assertEqual(audit.anchors(routes, contrasts)[0]["fewest_ticks"], [])
        with self.assertRaises(ValueError):
            audit.anchors(routes, contrasts[1:])


if __name__ == "__main__":
    unittest.main()
