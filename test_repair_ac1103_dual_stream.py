from collections import defaultdict
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import repair_ac1103_dual_stream as d


class DeliveryTests(unittest.TestCase):
    def routes(self):
        order = d.original.EDITORIAL_ORDER
        paths = [[a, b, *c] for a in order[:5] for b in order[5:7]
                 for c in ([order[7]], [order[8], order[9]], [order[8], order[10]])]
        paths.append(list(order[-2:]))
        events = defaultdict(list)
        for row, p in enumerate(paths):
            for j, e in enumerate(p):
                events[e].append(f"{row}:{j*2}")
        table = [dict(event=e, family=d.F, routes="|".join(v)) for e, v in events.items()]
        return table, {str(k): v for k, v in enumerate(paths)}, order

    def test_independent_routes_are_not_31_films(self):
        table, mapping, order = self.routes()
        result = d.routes(table, mapping, order)
        self.assertEqual(len(result), 31)
        self.assertEqual(result[-1]["chapters"], "12|13")
        with self.assertRaisesRegex(ValueError, "route selector"):
            d.routes(table+table[:1], mapping, order)
        with self.assertRaisesRegex(ValueError, "editorial scope"):
            d.routes(table, mapping, order[:-1])
        mapping["0"] = mapping["1"]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            d.routes(table, mapping, order)

    def test_reject_wrong_request_or_timing_source(self):
        bases = ["parent_frame"]*29+["runtime_ms"]*7+["event_ms"]*21
        cues = [dict(unit="u", basis=b, bus="VOICE" if i < 34 else "SE", sound_id=i,
                     request=str(i)) for i, b in enumerate(bases)]
        pages = [dict(event="u", requests=str(i)) for i in range(33)]
        pages[-1]["requests"] = "32|33"
        d.validate_audio(cues, pages)
        for change in [dict(request="229"), dict(sound_id=554), dict(basis="child_frame"),
                       dict(bus="BGM"), dict(request="12"), dict(unit="changed")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                d.validate_audio([dict(cues[0], **change)]+cues[1:], pages)
        with self.assertRaisesRegex(ValueError, "unpaired"):
            d.validate_audio(cues, pages[:-1])

    def test_no_nonzero_eos_trim(self):
        cue = dict(unit="ac1103_012", request="1085", source="x", bus="SE", granule=416001,
                   samples=416001, policy="full")
        wave = np.zeros((416001, 2), "<f4")
        with patch.object(d.fx, "source_wave", return_value=(wave, 0)):
            self.assertEqual(d.audio_cut(cue), (416000, "zero_eos_outside_editorial_boundary"))
            wave[-1, 0] = 1e-7
            with self.assertRaises(ValueError):
                d.audio_cut(cue)

    def test_only_looped_region_repeats(self):
        x = dict(local_first="0", local_end="2", frames="2", host_first="2", host_frames="5",
                 loop="2", mode="3")
        frames, visits = d.indices(x, 12)
        self.assertEqual(frames.tolist(), [2, 3])
        self.assertEqual(visits.tolist(), [0, 1])
        y = dict(x, local_first="2", local_end="5", frames="3")
        self.assertEqual(d.indices(y, 12)[1].tolist(), [0, 1, 2, 0, 1, 2, 0, 1])
        with self.assertRaisesRegex(ValueError, "incomplete source"):
            d.indices(y, 6)
        with self.assertRaisesRegex(ValueError, "trimmed movie"):
            d.indices(dict(y, frames="4"), 12)

    def test_held_loss_is_not_a_loop(self):
        row = dict(local_first=0, local_end=3, frames=3, host_first=0, host_frames=3, loop=0, mode=1)
        self.assertEqual(d.indices(row, 6)[1].tolist(), [0, 1, 2, 2, 2, 2])

    def test_draw_coverage_and_order(self):
        base = dict(event="x", name="base", screen="False", slot=5, child_order=1, tag=1,
                    local_first=0, local_end=2, frames=2, host_first=0, host_frames=2, loop=0, mode=0)
        fx = dict(base, tag=0, name="title", screen="True", width="416")
        film = np.empty((2, 1, 1, 3), "u1")

        def get(x):
            title = x["name"] == "title"
            color = np.full_like(film, 0 if title else 200)
            alpha = np.array([0, 255] if title else [255, 255], "u1").reshape(2, 1, 1)
            return color, alpha

        d.draw(film, {}, [fx, base], get, [])
        self.assertEqual(film[:, 0, 0, 0].tolist(), [200, 0])
        for batch in ([base, base], [fx], [], [dict(base, child_order=2), fx]):
            with self.assertRaises(ValueError):
                d.draw(film, {}, batch, get, [])

    def test_frame_grid_keeps_overlaps_and_millisecond_phase(self):
        pages = [dict(event="x", page=1, start=31, end=39), dict(event="x", page=2, start=38, end=40)]
        subs = [dict(text="甲", start_ms=1033, end_ms=1300), dict(text="乙", start_ms=1266, end_ms=1333)]
        chapters = [dict(event="x", old_first=30, start_frame=1, frames=10)]
        out = d.project(pages, subs, chapters)
        self.assertEqual([(d.duo.first_visible(c["start_ms"]), d.duo.first_visible(c["end_ms"]))
                          for c in out], [(2, 10), (9, 11)])
        self.assertEqual([c["text"] for c in out], ["甲", "乙"])
        self.assertEqual(subs[0]["start_ms"], 1033)
        with self.assertRaisesRegex(ValueError, "old subtitle"):
            d.project(pages, [dict(subs[0], start_ms=1034), subs[1]], chapters)
        with self.assertRaisesRegex(ValueError, "outside event"):
            d.project(pages, subs, [dict(chapters[0], frames=9)])

    def test_exact_shared_subsequence_not_entire_chapter(self):
        chapters = [dict(event="a", start_frame=0, frames=4), dict(event="b", start_frame=4, frames=6)]
        matches = d.repeated_runs("1234ab234c", chapters, 3)
        self.assertEqual(matches, [dict(left="a", right="b", left_offset=1, right_offset=2, frames=3)])
        self.assertFalse(d.repeated_runs("1234ab234c", chapters, 4))

    def test_caption_or_audio_difference_breaks_equivalence(self):
        film = np.ones((6, 1, 1, 3), "u1")
        pcm = np.zeros((6*d.SPF, 2), "<f4")
        pcm[-1, 0] = 1e-6
        chapters = [dict(event="a", start_frame=0, frames=3), dict(event="b", start_frame=3, frames=3)]
        captions = {"zh": [dict(text="甲", start_ms=0, end_ms=33)]}
        runs = d.repeats(film, pcm, chapters, captions)
        self.assertEqual([v[0]["frames"] for v in runs.values()], [3, 2, 2])
        captions["zh"][0]["end_ms"] = 100
        self.assertFalse(d.repeats(film, pcm, chapters, captions)["picture_pcm_text"])

    def test_refuses_rebuild_or_missing_release(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaisesRegex(ValueError, "missing comparison"):
                d.run(root, "verify")
            (root/d.OUT).mkdir()
            with self.assertRaisesRegex(ValueError, "refuse overwrite"):
                d.run(root, "build")


if __name__ == "__main__":
    unittest.main()
