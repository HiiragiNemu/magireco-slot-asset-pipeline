import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_native416_branch_edits as br


class BranchEdits(unittest.TestCase):
    def test_order_preserves_all_alternatives_and_stable_ties(self):
        paths = [["p", k, "out"] for k in ("2", "1", "3")]
        self.assertEqual(br.order_by_route(["p", "3", "out", "2", "1"], paths), ["p", "3", "2", "1", "out"])

    def test_incomplete_cyclic_or_reentrant_route_cannot_be_flattened(self):
        for routes in ([["a"]], [["a", "a", "b"]], [["a", "b"], ["b", "a"]], [["a", "z"]]):
            with self.assertRaises(ValueError):
                br.order_by_route(["a", "b"], routes)
        with self.assertRaises(ValueError):
            br.order_by_route(["a", "b", "a"], [["a", "b"]])

    def test_persistent_and_nonpersistent_are_different_clocks(self):
        fields = [1, 4]*3+[-1]
        self.assertEqual(br.movie_clock(fields, [0, 3, 1], 4, 2, 8), [None, 0, 1, 2, 3, 2, 3, 2])
        self.assertEqual(br.movie_clock(fields, [0, 3, 0], 4, 2, 8), [None, 0, 1, 2, 3, None, None, None])
        self.assertEqual(br.movie_clock(fields, [0, 2, 1], 4, 0, 8), [None, 0, 1, 2, 3, 0, 1, 2])
        self.assertEqual(br.movie_clock(fields, [0, 1, 1], 4, 0, 8), [None, 0, 1, 2, 3, 3, 3, 3])
        self.assertEqual(br.movie_clock(fields, [0, 3, 1], 4, 2, 3), [None, 0, 1])

    def test_no_default_for_unknown_mapping(self):
        for f, mode, loop in (([0, 9]*3+[-1], 3, 0), ([0, 9]*3+[0], 3, 3),
                              ([0, 9]*3+[-1], 2, 3), ([0, 9]*3+[-1], 1, 10)):
            with self.assertRaises(ValueError):
                br.movie_clock(f, [0, mode, 1], 10, loop, 12)

    def test_relocate_keeps_the_subframe_sample_offset(self):
        pcm = np.zeros((9*1600, 2), dtype=np.float32)
        pcm[1601:3501, 0] = .5
        chapters = [dict(event="b", start_frame=0, end_frame_exclusive=4),
                    dict(event="a", start_frame=4, end_frame_exclusive=9)]
        voice = dict(chapter=1, destination_sample=1601, samples=1900, bus="VOICE",
                     request=1, sound_id=2, source="path", sha256="digest")
        page = dict(event="b", new_start=1, new_end=3, request=1, start_sample=1601,
                    recording="digest", page=2)
        sheet, clips, captions = br.relocate(["a", "b"], chapters, pcm, [voice], [page])
        self.assertEqual(sheet[1]["start_frame"], 5)
        self.assertEqual(clips[0]["start"], 9601)
        self.assertEqual((captions[0]["start"], captions[0]["end"]), (6, 8))
        for bad in (dict(page, new_end=5), dict(page, start_sample=1600), dict(page, recording="different")):
            with self.assertRaises(ValueError):
                br.relocate(["a", "b"], chapters, pcm, [voice], [bad])
        with self.assertRaises(ValueError):
            br.relocate(["a", "b"], chapters, pcm, [dict(voice, samples=4800)], [page])

    def test_visual_coincidence_ends_when_a_layer_differs(self):
        left = [(("v", i),) for i in range(30)]
        right = left.copy()
        right[12] += (("add", 0),)
        self.assertEqual(br.suffix(left, right), 17)
        self.assertEqual(br.suffix(left, left[2:]), 28)
        self.assertEqual(br.suffix(left, []), 0)

    def test_scheduled_tail_must_actually_be_zero_even_if_masters_match(self):
        events = [br.E7, br.E8, br.E10]
        ledger, schedule, cues = {}, {}, []
        for j, e in enumerate(events):
            start = j*300
            ledger[e] = dict(start_frame=start, end_frame_exclusive=start+300)
            steps = [(e,)]*280+[("same",)]*15
            schedule[e] = steps, steps
            cues += [dict(unit=e, request=946, bus="SE", destination_sample=(start+35)*1600, samples=265*1600-27),
                     dict(unit=e, request=33, bus="SE", destination_sample=(start+279)*1600,
                          samples=4*1600, source="effect.ogg")]
        master = np.zeros((900*1600, 2), dtype="f4")
        sample = np.zeros((4*1600, 2), dtype="f4")
        with patch.object(br.clock, "audio", return_value=sample):
            rows = br.victory_pairs(schedule, ledger, master, cues, [])
            self.assertEqual([x["matching_whole_frames_bound"] for x in rows], [20]*3)
            sample[-1] = 1e-8
            with self.assertRaisesRegex(ValueError, "secondary effect"):
                br.victory_pairs(schedule, ledger, master, cues, [])
