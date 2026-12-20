from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from tools.frida_runtime_probe import build_zh_longform_delivery as d


class RepostTests(unittest.TestCase):
    def test_positive_set_never_inferred_from_size_or_owner_receipts(self):
        self.assertEqual(set(d.PROGRAMMES), {4, 7, 8, 22, 37, 38, 40, 41, "ac5208", "ac5303"})
        self.assertEqual(set(d.SIGNATURES), set(d.PROGRAMMES))
        names = {n for q in d.PROGRAMMES.values() for n in q[0].split("_")}
        self.assertTrue(names.isdisjoint({"ac1102", "ac0931", "ac6003", "ac6004", "ac6005"}))
        self.assertFalse(any(n.startswith("ac71") for n in names))
        self.assertEqual(set(d.fixes.HISTORY), set(d.HIST))
        self.assertEqual(d.LINK, {8, 38, 41})

    def test_original_timestamps_do_not_drift_on_repeat(self):
        for i in range(26000):
            self.assertEqual(d.frame(i*1000//30), i)
        self.assertEqual(d.frame(9566), 287)
        self.assertEqual(d.frame(9567), 288)

    def test_concurrent_speakers_have_two_lines(self):
        z = {"meta": {"frames": 4}, "track": [[0, 3, "甲"], [2, 4, "乙"]]}
        self.assertEqual(list(d.mask_frames(z)), [1, 1, 2, 1])
        z["track"].append([2, 3, "丙"])
        with self.assertRaises(ValueError):
            d.mask_frames(z)
        z["track"] = [[2, 5, "丙"]]
        with self.assertRaises(ValueError):
            d.mask_frames(z)

    def test_two_missing_requests_are_insertions_not_overwrites(self):
        data = [list(x) for x in d.fixes.EXTRA["ac5208"]]
        self.assertEqual([x[0] for x in data], [109, 304])
        old = [[97, 123, "甲"], [478, 495, "乙"], [478, 499, "丙"]]
        z = dict(key="ac5208", prev=old, track=sorted(old + data))
        self.assertEqual(list(d.edits(z)), [([None, None, ""], x) for x in data])

    def test_reject_spurious_or_shifted_audio(self):
        reference = np.random.default_rng(7).normal(size=512)
        mixed = np.zeros(16000)
        mixed[2024:2536] = reference
        self.assertEqual(d.locate_sound(mixed, reference, 2000), (2024, 1.0))
        for mix, pos in [(mixed, 4000), (mixed * 0, 2000)]:
            with self.assertRaises(ValueError):
                d.locate_sound(mix, reference, pos)

    def test_only_zh_mp4_flat(self):
        with TemporaryDirectory() as base:
            folder = Path(base)
            plan = [{"filename": "01_x__zh.mp4"}]
            (folder / "01_x__zh.mp4").touch()
            d.flat(folder, plan)
            (folder / "story7__zh.mp4").touch()
            with self.assertRaises(ValueError):
                d.flat(folder, plan)


if __name__ == "__main__":
    unittest.main()
