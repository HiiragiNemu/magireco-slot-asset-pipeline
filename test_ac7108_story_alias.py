"""Exact source links, repeat and audio boundaries; no live media required."""
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac7108_story_alias as alias
from tools.frida_runtime_probe import audit_native416_story_digest as digest


class StoryLinks(unittest.TestCase):
    def setUp(self):
        self.link = dict(type3_ordinal=7, target_name="ac7109_001",
                         instance_offset_frames=0, target_frame_count=2550)
        self.scene = dict(name="ac7108_001", scene_references=[self.link], presentation_frame_count=2550)
        self.cut = dict(type3_ordinal=7, name="ac7109_001", frame_count=2550, scene_start_frame=0)

    def test_nonmatching_name_is_not_an_orphan(self):
        self.assertEqual(alias.linked(self.scene, self.cut), ("o8YdP8vR", 2550))
        for field, value in [("type3_ordinal", 1), ("name", "ac7108_001"),
                             ("scene_start_frame", 1), ("frame_count", 2549)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                alias.linked(self.scene, dict(self.cut, **{field: value}))

    def test_mismatched_link(self):
        for field, value in [("target_name", "ac7109_002"), ("type3_ordinal", 6),
                             ("target_frame_count", 2551), ("instance_offset_frames", 1)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                alias.linked(dict(self.scene, scene_references=[dict(self.link, **{field: value})]), self.cut)
        for links in [[], [self.link, self.link]]:
            with self.assertRaises(ValueError):
                alias.linked(dict(self.scene, scene_references=links), self.cut)

    def test_voice_tail_not_an_inferred_stop(self):
        waves = {9169: np.full((5, 2), .0001)}
        rows = [dict(request=9169, predicted_sample=10), dict(request=9170, predicted_sample=13)]
        hit, = alias.overlap(rows, waves)
        self.assertEqual((hit["samples"], hit["nonzero"], hit["stop_proven"]), (2, 4, False))
        rows[-1]["predicted_sample"] = 15
        self.assertEqual(alias.overlap(rows, waves), [])
        with self.assertRaises(ValueError):
            alias.overlap(rows[::-1], waves)


class StoryDigest(unittest.TestCase):
    def test_only_maximal_exact_runs(self):
        self.assertEqual(alias.repeated_runs("ABCDEFABCDEX", 4),
                         [dict(first=0, second=6, frames=5, distinct=5)])
        self.assertEqual(alias.repeated_runs("ABCDXABED", 3), [])
        with self.assertRaises(ValueError):
            alias.repeated_runs("A", 1)

    def test_keep_interruption_and_isolated_matches(self):
        cut = digest.exact_tail("ABCDEFG", "ZBCQEFG")
        self.assertEqual(cut, dict(length=3, start=4, distinct=3, other_equal=2, different=2))
        self.assertEqual(digest.exact_tail("ABC", "ABZ")["length"], 0)
        self.assertEqual(digest.exact_tail("ABC", "ABC")["start"], 0)
        with self.assertRaises(ValueError):
            digest.exact_tail("AB", "ABC")

    def test_still_frame_is_not_a_moving_repeat(self):
        self.assertEqual(digest.classify(digest.exact_tail("AA", "AA"), None, None),
                         "NO_MOVING_DUPLICATE_PROVEN")
        self.assertEqual(digest.classify(digest.exact_tail("AB", "AB"), None, None),
                         "SOURCE_PICTURE_ONLY")

    def test_float_pcm_exact_zero_not_threshold(self):
        pcm = np.zeros((6, 2), dtype="f4")
        pcm[2, 1] = 1e-7
        silent, tail = digest.audio_window(pcm, 3, 6), digest.audio_window(pcm, 0, 3)
        self.assertEqual((tail["last_nonzero"], tail["above_001"]), (2, 0))
        self.assertEqual((silent["last_nonzero"], silent["nonzero_samples"]), (-1, 0))
        match = digest.exact_tail("AB", "AB")
        self.assertEqual(digest.classify(match, silent, tail), "REPEATED_PICTURE_DISTINCT_PCM_HOLD")
        self.assertEqual(digest.classify(match, tail, silent), "REPEATED_PICTURE_SECOND_ZERO_PCM")
        self.assertEqual(digest.classify(match, tail, tail), "MATCHED_PICTURE_AND_PCM")

    def test_invalid_pcm(self):
        pcm = np.zeros((6, 2), dtype="f4")
        for begin, end in ((-1, 6), (2, 7), (3, 3)):
            with self.assertRaises(ValueError):
                digest.audio_window(pcm, begin, end)
        pcm[2, 0] = np.nan
        with self.assertRaises(ValueError):
            digest.audio_window(pcm, 0, 6)

    def test_schedule_must_cover_half_open_frames(self):
        rows, sources = [], {}
        for k in range(3):
            for begin, end in (digest.SPANS if k < 2 else [(0, 30)]):
                code = str(len(rows))
                rows.append(dict(identity=code, event=f"ac7108_{k+1:03}", start=begin, end=end, name=code))
                sources[code] = dict(name=code, frames=end-begin, identity=code)
        ordered = digest.ordered_sources("ac7108", [], [], rows[::-1], sources)
        self.assertEqual([x[1] for x in ordered], [0, 450, 1500, 2550, 3000, 4050, 5100])
        rows[2]["start"] = 1499
        with self.assertRaises(ValueError):
            digest.ordered_sources("ac7108", [], [], rows, sources)


if __name__ == "__main__":
    unittest.main()
