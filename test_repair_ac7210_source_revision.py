import unittest
from pathlib import Path

import numpy as np

from tools.frida_runtime_probe import repair_ac7210_source_revision as rev


class RocketRevision(unittest.TestCase):
    def test_only_an_explicit_hold_may_extend_a_clip(self):
        clip = np.array([[3, 5], [7, 9]], dtype="u1")
        film = np.zeros((5, 2), dtype="u1")
        row = dict(start=1, end=3, hold=2)
        self.assertEqual(rev.place(film, clip, row, 1), 5)
        self.assertEqual(film.tolist(), [[0, 0], [3, 5], [7, 9], [7, 9], [7, 9]])
        for bad in [dict(hold=3), dict(hold=-1), dict(end=2), dict(start=2)]:
            with self.assertRaises(ValueError):
                rev.place(film, clip, {**row, **bad}, 1)

    def test_caption_band_is_hashable_and_contains_no_chroma(self):
        yuv = np.zeros((3, rev.legacy.Y*3//2), dtype="u1")
        yuv[:, rev.legacy.Y:] = 254
        yuv[2, 154*416:155*416] = 9
        band = rev.band(yuv)
        self.assertTrue(band.flags.c_contiguous)
        self.assertEqual(band.shape, (3, 78, 416))
        self.assertEqual(band.sum(), 416*9)
        self.assertEqual(rev.sha(band), rev.sha(band.tobytes()))

    def test_individual_vetoes(self):
        good = dict(visible=971, ambiguous=0, collapsed=0, mean=.5, peak=.9, yuv_mean=1.2)
        rev.ensure_quality(good)
        for key, value in (("visible", 940), ("ambiguous", 1), ("collapsed", 1), ("mean", .61),
                           ("peak", 1.31), ("yuv_mean", 1.7)):
            with self.assertRaises(ValueError):
                rev.ensure_quality({**good, key: value})

    def test_only_group_eight_can_change(self):
        def item(g):
            return dict(group=g, family="ac7210" if g == 8 else str(g), edition="zh", automatic_qa="PASSED",
                        human_status="HUMAN_PLAYBACK_REQUIRED", publish_status="DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES",
                        frame_count=1354 if g == 8 else 3000, review_file=str(g), sha256=str(g), audio_profile="no_bgm")
        queue = [item(g) for g in sorted(set(range(1, 36))-rev.watch.HOLD)]
        queue[0]["frame_count"] += 74896-sum(x["frame_count"] for x in queue)
        held = [item(g) for g in rev.watch.HOLD for _ in range(3)]
        replacement = dict(item(8), sha256="new", path="new.mp4", probe_sha256="probe")
        rows, changes = rev.replace_item(queue, held, [], replacement, Path("test"), "hash")
        self.assertEqual([a["group"] for a, b in zip(queue, rows) if a != b], [8])
        self.assertEqual(changes[0]["old_sha256"], "8")
        for bad in [dict(edition="none"), dict(human_status="PASS"), dict(sha256="8"),
                    dict(sha256="1"), dict(sha256="7"), dict(frame_count=1353)]:
            with self.assertRaises(ValueError):
                rev.replace_item(queue, held, [], {**replacement, **bad}, Path("test"), "hash")
