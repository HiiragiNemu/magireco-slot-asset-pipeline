import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac0915_editorial_splices as edit

SPF = edit.SPF


class IslandEdits(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(event="a", title="intro", start_frame=0, end_frame_exclusive=3),
                     dict(event="b", title="win", start_frame=3, end_frame_exclusive=6)]
        self.grid = {x["event"]: x for x in self.rows}
        self.pcm = np.zeros((6*SPF, 2), dtype="f")
        self.pcm[3*SPF:3*SPF+5] = .125
        self.source = {"a": ["x", "y", "z"], "b": ["q", "y", "z"]}
        self.drop = {"a": (1, "b", 1)}
        self.cue = dict(chapter=2, request_id=20, sound_id=2, bus="VOICE",
                        source={"sha256": "v"}, destination_sample=3*SPF, samples=5)
        self.page = dict(event="b", new_start=3, new_end=4, request=20, samples=5, start_sample=3*SPF,
                         recording="v", retained=True)

    def approve(self):
        return edit.authorize(self.drop, self.source, self.grid, self.pcm, [self.cue], [self.page])

    def test_cumulative_audio_and_caption_shift(self):
        keep = self.approve()
        self.assertEqual(keep, {"a": 1, "b": 3})
        grid, requests, pages, out = edit.rebind(self.rows, keep, self.pcm, [self.cue], [self.page])
        self.assertEqual(grid[-1]["end_frame_exclusive"], 4)
        self.assertEqual((requests[0]["start"], requests[0]["end"]), (SPF, SPF+5))
        self.assertTrue(np.array_equal(out[SPF:], self.pcm[3*SPF:]))
        self.assertEqual((pages[0]["new_start"], pages[0]["new_end"]), (1, 2))

    def test_one_nonzero_sample_blocks_both_ends(self):
        for i in (SPF, 3*SPF-1, 4*SPF, 6*SPF-1):
            self.pcm[i, 1] = .1
            with self.assertRaises(ValueError):
                self.approve()
            self.pcm[i, 1] = 0

    def test_even_scheduled_silence_or_a_caption_vetoes_cut(self):
        with self.assertRaises(ValueError):
            edit.guard(1, 3, self.pcm, [dict(destination_sample=SPF-1, samples=2)], [])
        with self.assertRaises(ValueError):
            edit.guard(1, 3, self.pcm, [], [dict(new_start=2, new_end=3)])
        edit.guard(1, 3, self.pcm, [dict(destination_sample=0, samples=SPF)], [self.page])

    def test_correspondence_must_survive_and_be_complete(self):
        self.drop["b"] = (1, "a", 1)
        with self.assertRaises(ValueError):
            self.approve()
        self.drop.pop("b")
        self.source["b"][-1] = "Y"
        with self.assertRaises(ValueError):
            self.approve()
        self.source["a"][-1] = self.source["b"][-1] = ()
        with self.assertRaises(ValueError):
            self.approve()

    def test_no_unbound_voice_or_copied_bgm(self):
        for q, pages in [(self.cue, []), (dict(self.cue, bus="BGM"), []),
                         (self.cue, [dict(self.page, recording="wrong")])]:
            with self.assertRaises(ValueError):
                edit.rebind(self.rows, self.approve(), self.pcm, [q], pages)

    def test_return_reference_not_extra_chapter(self):
        row = dict(bound_units="a>b>a", wrap_to_first="True", result="RETURN_TO_HEAD", row="1", events="a>b>a")
        result, = edit.routes_after([row], self.rows)
        self.assertEqual(result["retained_chapters"], [1, 2])
        self.assertEqual(result["terminal_reference"], 1)
        for delta in (dict(bound_units="a>b>b"), dict(wrap_to_first="False"), dict(bound_units="b>a>a")):
            with self.assertRaises(ValueError):
                edit.routes_after([dict(row, **delta)], self.rows)
