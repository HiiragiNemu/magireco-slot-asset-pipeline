import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_slot_hd_comparison as hd


class ComparisonTest(unittest.TestCase):
    def test_must_match_pack_not_identical_filename_or_forged_resolution(self):
        movie = dict(name="X", frames="300", raw_sha256="A", identity="patch:34", opaque="300")
        original = dict(package="patch", index="34", width="416", height="232", name="X",
                        raw_sha256="A", color_packets="300", alpha_packets="300")
        hd.bind_movie(movie, original)
        for changes in [dict(package="main"), dict(height="720"), dict(raw_sha256="B"), dict(alpha_packets="299")]:
            with self.assertRaises(ValueError):
                hd.bind_movie(movie, {**original, **changes})

    def test_se_tail_does_not_move_primary_end(self):
        lead = dict(frames="524", identity="patch:58", name="clip", raw_sha256="A", yuv_sha256="B")
        loop = dict(frames="30", identity="patch:59", name="clip_lp")
        chapter = dict(name="clip", event="e", request="q", loop="524", period="30", cut_frames="554",
                       editorial_tail="120")
        mark = dict(start_frame="1415", loop_start="1939", first_pass_end="1969", end_frame_exclusive="2089",
                    event="e", request="q", ja="a", title="b", editorial_tail="120")
        row = hd.timing(chapter, mark, lead, loop, 1415)
        self.assertEqual((row["review_end_exclusive"], row["lp_frames"], row["editorial_frames"]), (1939, 30, 120))
        self.assertFalse(row["native_hd_verified"] or row["same_cut_verified"])
        with self.assertRaises(ValueError):
            hd.timing(chapter, dict(mark, loop_start="2089"), lead, loop, 1415)

    def test_signature_uses_relative_light_and_ignores_margins(self):
        y = np.full((hd.H, hd.W), 8, np.uint8)
        y[:, hd.W//2:] = 132
        z = y+50
        z[:12] = 254
        z[:, :16] = 0
        before = hd.gradient(y)
        self.assertTrue(np.any(before))
        np.testing.assert_array_equal(before, hd.gradient(z))
        self.assertFalse(np.array_equal(hd.gradient(255-y), before))
        with self.assertRaises(ValueError):
            hd.gradient(y.T)

    def test_pick_five_distinct_sections_not_blank_or_tail(self):
        a = np.zeros((12, hd.H*hd.W*3//2), np.uint8)
        with self.assertRaises(ValueError):
            hd.locate(a)
        a[:, :hd.H*hd.W].reshape(12, hd.H, hd.W)[:, :, hd.W//2:] = np.arange(12)[:, None, None]*12
        self.assertEqual([t for t, _ in hd.locate(a)], [1, 3, 6, 8, 11])

    def test_control_rejects_collisions_and_short_read(self):
        y = np.zeros((hd.H, hd.W), np.uint8)
        rows = [dict(review_frame=i, event=str(i), source_code=hd.gradient(y).tobytes().hex()) for i in (0, 1)]
        with patch.object(hd.subprocess, "check_output", return_value=y.tobytes()):
            with self.assertRaisesRegex(ValueError, "dropped"):
                hd.review_anchors("fake", rows)
        with patch.object(hd.subprocess, "check_output", return_value=y.tobytes()*2):
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                hd.review_anchors("fake", rows)


if __name__ == "__main__":
    unittest.main()
