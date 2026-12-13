from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_slot_hd_cut_coverage as c


class CutCheck(unittest.TestCase):
    def setUp(self):
        self.seq = [((1 << 110)-1) << (120*i) for i in range(8)]
        self.t = np.arange(len(self.seq))/30

    def test_half_open_window_and_unrelated_ends(self):
        got = c.coverage(self.seq, np.arange(10)/30, [0, *self.seq, 0], 1/30)
        self.assertEqual(got["status"], c.ALIGNED)
        self.assertEqual((got["first_candidate_frame"], got["candidate_end_exclusive"]), (1, 9))
        self.assertFalse(got["native_hd_verified"] or got["same_cut_verified"] or got["replacement_approved"])

    def test_doubled_and_quantized_with_last_sample(self):
        times = np.round(np.arange(16)/60, 3)
        twice = [z for z in self.seq for _ in range(2)]
        good = c.coverage(self.seq, times, twice, 0.)
        self.assertEqual((good["status"], good["multiply_sampled_ticks"]), (c.ALIGNED, 8))
        twice[-1] = 0
        got = c.coverage(self.seq, times, twice, 0.)
        self.assertEqual((got["status"], got["picture_spans"]), (c.CHANGE, [[7, 8]]))

    def test_missing_tick_is_not_a_matching_still(self):
        keep = [1, 2, 5, 6]
        got = c.coverage([0]*8, self.t[keep], [0]*4, 0.)
        self.assertEqual((got["status"], got["missing_spans"]), (c.CLOCK, [[0, 1], [3, 5], [7, 8]]))
        got = c.coverage(self.seq, self.t, self.seq, 20.)
        self.assertEqual(got["missing_ticks"], 8)

    def test_one_displaced_picture_and_reordered_sequence(self):
        for a, b in ((0, 1), (2, 4), (6, 7), (1, 7)):
            seq = list(self.seq)
            seq[a], seq[b] = seq[b], seq[a]
            got = c.coverage(self.seq, self.t, seq, 0.)
            self.assertEqual((got["status"], got["changed_ticks"]), (c.CHANGE, 2))

    def test_different_frame_rate_is_not_silent_approval(self):
        got = c.coverage([0]*30, np.arange(24)/24, [0]*24, 0.)
        self.assertEqual((got["status"], got["missing_ticks"]), (c.CLOCK, 6))
        self.assertFalse(got["same_cut_verified"])

    def test_invalid_times(self):
        for ts in (self.t[:-1], self.t*0, self.t[::-1], self.t+np.nan):
            with self.assertRaises(ValueError):
                c.coverage(self.seq, ts, self.seq, 0)
        with self.assertRaises(ValueError):
            c.coverage(self.seq, self.t, self.seq, np.inf)

    def test_five_matches_still_allow_a_missing_interior_shot(self):
        seq = [self.seq[7]]*300
        points = []
        for i, j in enumerate(range(30, 300, 60)):
            seq[j] = self.seq[i]
            points.append(dict(fifth=i+1, local_frame=j, source_code=f"{seq[j]:x}"))
        ex = c.challenge(seq, points, np.arange(300)/30, seq)
        self.assertEqual(ex["locator"], c.loc.READY)
        self.assertEqual(ex["compare"]["picture_spans"], [[ex["start"], ex["end_exclusive"]]])
        self.assertEqual(ex["compare"]["changed_ticks"], 30)

    def test_hash_before_inspection(self):
        with TemporaryDirectory() as tmp, patch.object(c.loc, "baseline", return_value=([], [])), \
                patch.object(c.loc, "inspect_local") as probe:
            candidate = Path(tmp)/"fixture.mp4"
            candidate.write_bytes(b"data")
            for bad in ("", "0"*64, "z"*64):
                with self.assertRaises(ValueError):
                    c.analyze(None, candidate, bad, {})
            probe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
