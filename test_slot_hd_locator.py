from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_slot_hd_locator as loc


class TransformationLocator(unittest.TestCase):
    def setUp(self):
        self.fp = [((1 << 128)-1) << (i*150) for i in range(5)]
        self.points = [dict(event="one", fifth=i+1, local_frame=30*(i+1), source_code=f"{z:x}")
                       for i, z in enumerate(self.fp)]
        self.main = [dict(event="one", title="a", main_frames=180)]
        self.seconds = np.arange(1., 6.)

    def test_shift_and_different_frame_rates(self):
        for rate in (24, 25, 30, 48, 60, 24000/1001):
            ts = np.arange(0, 13, 1/rate)
            samples = [0]*len(ts)
            for t, x in zip(self.seconds, self.fp):
                samples[round((t+4.5)*rate)] = x ^ 15
            state, match = loc.locate(self.points, ts, samples)
            self.assertEqual(state, loc.READY)
            self.assertLess(abs(np.median([x[1] for x in match])-4.5), 1/24)

    def test_repeat_is_not_unique(self):
        state, match = loc.locate(self.points, np.arange(1., 11.), self.fp*2)
        self.assertEqual((state, match), ("AMBIGUOUS", []))

    def test_displaced_reordered_missing_or_wrong_footage(self):
        for stamps, codes in [(self.seconds*1.2, self.fp), (self.seconds, self.fp[::-1]),
                              (self.seconds, self.fp[:-1]+[0]), (self.seconds, [0]*5),
                              (self.seconds+[0, 0, .1, 0, 0], self.fp)]:
            self.assertEqual(loc.locate(self.points, stamps, codes), ("NO_FIVE_POINT_ALIGNMENT", []))
        with self.assertRaises(ValueError):
            loc.locate(self.points[1:], self.seconds, self.fp)

    @staticmethod
    def info(**extra):
        v = dict(width=1280, height=720, codec_name="h264", avg_frame_rate="30/1",
                 sample_aspect_ratio="1:1", time_base="1/90000")
        v.update(extra)
        return dict(streams=[v], frames=[dict(width=v["width"], height=v["height"], pts=90000+i*3000)
                                         for i in range(6)])

    def test_720p_dimensions_not_evidence_of_a_native_master(self):
        meta, seconds = loc.video_info(self.info())
        self.assertTrue(meta["raster_at_least_720p"])
        self.assertEqual(seconds[0], 0)
        self.assertAlmostEqual(seconds[5], 1/6)
        self.assertEqual(meta["start_pts"], 90000)

    def test_wrong_geometry_and_clock(self):
        for info in (self.info(width=900), self.info(side_data_list=[{"rotation": 90}]),
                     self.info(sample_aspect_ratio="2:1"), self.info(time_base="-1/30")):
            with self.assertRaises(ValueError):
                loc.video_info(info)
        for bad in (dict(pts=90000), dict(width=1920), dict(interlaced_frame=1), dict(pts=None)):
            info = self.info()
            info["frames"][1].update(bad)
            with self.assertRaises(ValueError):
                loc.video_info(info)

    def test_partial_matches_and_raster_never_promote(self):
        with TemporaryDirectory() as td:
            path = Path(td)/"reference.mp4"
            path.write_bytes(b"stub")
            with patch.object(loc, "inspect_local", return_value=({"raster_at_least_720p": True}, self.seconds)), \
                    patch.object(loc, "codes", return_value=self.fp):
                report = loc.evaluate(path, loc.file_sha256(path), self.main, self.points)
                self.assertEqual(report["results"][0]["status"], "PARTIAL_WINDOW_ONLY")
                self.assertFalse(report["native_hd_verified"] or report["same_cut_verified"] or
                                 report["replacement_approved"])

    def test_wrong_hash_stops_before_decode(self):
        with TemporaryDirectory() as td, patch.object(loc, "inspect_local") as probe:
            path = Path(td)/"test.mp4"
            path.write_bytes(b"not a movie")
            with self.assertRaisesRegex(ValueError, "candidate hash"):
                loc.evaluate(path, "A"*64, self.main, self.points)
            probe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
