import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac1103_secondary_boundaries as audit


class SecondaryBounds(unittest.TestCase):
    def test_disjoint_effects_only(self):
        self.assertEqual(audit.concurrent([5, 35], [8]), {5: "primary", 35: "primary", 8: "secondary"})
        for base, second in [([5, 5], [7]), ([5, 35], [5]), ([5], [8]), ([5, 35], [7, 8])]:
            with self.assertRaises(ValueError):
                audit.concurrent(base, second)

    def test_darkness_outlasts_primary_but_not_edit_and_audio_outlasts_both(self):
        wave = np.zeros((102197, 2), dtype=np.float32)
        wave[100671, 1] = .01
        x = audit.bounds(103, 78, 30, 113, list(range(30)), wave)
        self.assertEqual((x["primary_overrun"], x["beyond_edit_frames"]), (5, 0))
        self.assertEqual((x["raw_audio_over_edit"], x["signal_over_edit"]), (46197, 44672))
        self.assertEqual((x["signal_frame_end"], x["next_event_overlap_if_unstopped"]), (141, 28))
        self.assertFalse(x["auto_add"] or x["stop_observed"])

    def test_next_sequence_is_not_appended_and_distinct_is_not_duration(self):
        ids = list(range(115))+[0, 2, 15, 20, 35]
        x = audit.bounds(95, 85, 120, 155, ids, np.ones((44101, 2)))
        self.assertEqual((x["secondary_end"], x["primary_overrun"], x["beyond_edit_frames"]), (205, 110, 50))
        self.assertEqual((x["unique_outside_edit_window"], x["signal_over_edit"]), (45, 0))

    def test_reject_wrong_track_bounds_or_all_zero(self):
        for pos, n, wave in [(3, 30, np.ones((2, 2))), (1, 2, np.ones((2, 2))),
                             (1, 30, np.zeros((2, 2))), (1, 30, np.full((2, 2), np.inf))]:
            with self.assertRaises(ValueError):
                audit.bounds(3, pos, n, 10, list(range(30)), wave)
