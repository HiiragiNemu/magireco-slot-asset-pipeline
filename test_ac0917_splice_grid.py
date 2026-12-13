import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from tools.frida_runtime_probe import audit_ac0917_splice_grid as grid


class SpeechJoinTests(unittest.TestCase):
    def test_every_ass_time_roundtrips_on_the_picture_grid(self):
        for n in range(2735):
            self.assertEqual(grid.first_visible(10*grid.cs_for_frame(n)), n)
        self.assertEqual(grid.cs_for_frame(104), 346)
        self.assertEqual(grid.first_visible(3470), 105)
        with self.assertRaises(ValueError):
            grid.cs_for_frame(-1)

    def test_voice_end_keeps_its_last_partial_frame(self):
        part = dict(event="e", presentation_frames=93,
                    non_movie_text_z2d_nodes=[dict(node="t", event_global_start_frame=3,
                                                   event_global_end_frame_inclusive=22)],
                    subtitles=[dict(start_frame=3, page_index=1, page_count=1, z2d_name="t",
                                    voice_request_id=999,
                                    timing_evidence="official_event_audio_component_event_global_start_ms",
                                    subtitle_end_policy="max_official_voice_end_and_exact_final_page_host_end")])
        start = 3*grid.SPF
        self.assertEqual(grid.page_bounds(part, 0, start, 92*grid.SPF+1), (3, 93))
        self.assertEqual(grid.page_bounds(part, 0, start, 11*grid.SPF), (3, 23))
        with self.assertRaises(ValueError):
            grid.page_bounds(part, 0, start, 93*grid.SPF+1)
        part["subtitles"][0]["timing_evidence"] = "child_local"
        with self.assertRaises(ValueError):
            grid.page_bounds(part, 0, start, 11*grid.SPF)

    def test_masks_catch_missing_wrong_and_stale_pages(self):
        m = np.zeros((9, 3, 2), dtype=bool)
        m[1:4, 0] = m[4:8, 1] = True
        grid.page_masks(m, [(1, 4), (4, 8)])
        for windows in [[(1, 4)], [(1, 5), (5, 8)], [(0, 4), (4, 8)], [(1, 3), (4, 8)]]:
            with self.assertRaises(ValueError):
                grid.page_masks(m, windows)
        m[4:8] = m[3]
        with self.assertRaises(ValueError):
            grid.page_masks(m, [(1, 4), (4, 8)])

    def test_join_requires_complete_voice_and_subtitle_and_exact_event_match(self):
        cuts = dict(a=dict(event="a", old_end=5, end_frame_exclusive=5),
                    b=dict(event="b", old_start=9, start_frame=5))
        route = [dict(row="3", source="xa|b"), dict(row="6", source="a|b|z")]
        cue = dict(event="a", end=8000)
        page = dict(event="a", new_end=5)
        row, = grid.joins(cuts, route, [cue], [page])
        self.assertEqual((row["native_rows"], row["left_audio_slack"], row["left_text_slack"]), ("6", 0, 0))
        for x, p in [(dict(cue, end=8001), page), (cue, dict(page, new_end=6))]:
            with self.assertRaises(ValueError):
                grid.joins(cuts, route, [x], [p])

    def test_text_preserved_retime_does_not_rewrite_source(self):
        with TemporaryDirectory() as d:
            path = Path(d)/"original.ass"
            line = "Dialogue: 0,0:00:03.47,0:00:04.00,Default,,0,0,0,,保留,文字"
            text = "[Events]\n"+line+"\n"+line.replace("保留", "不留")+"\n"
            path.write_text(text, encoding="utf-8-sig")
            script = grid.project_ass(path, [dict(retained=True, start_cs=346, end_cs=400),
                                             dict(retained=False)]).decode("utf-8-sig")
            self.assertEqual(script, "[Events]\n"+line.replace("03.47", "03.46")+"\n")
            self.assertEqual(path.read_text(encoding="utf-8-sig"), text)

    def test_dark_frames_require_every_pixel_and_keep_boundary_runs(self):
        a = np.zeros((8, 2, 3), dtype="u1")
        a[3, 1, 1] = 1
        self.assertEqual(grid.dark_spans(a), [[0, 3], [4, 8]])
        self.assertEqual(grid.dark_spans(a+1), [])
