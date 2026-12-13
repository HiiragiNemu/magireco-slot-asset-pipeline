from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import repair_ac0917_editorial_control as edit


def example():
    table, ids, cuts = {}, {}, {}
    cursor = 0
    for e, size, dest, tail in ((edit.E4, 300, edit.E3, 270), (edit.E3, 300, edit.E3, 270),
                                (edit.E8, 280, edit.E9, 143), (edit.E9, 280, edit.E9, 143)):
        cuts[e] = dict(start_frame=cursor, end_frame_exclusive=cursor+size)
        cursor += size
        idx = len(table)
        table[e] = []
        for i in range(size):
            ordinal = i if size == 300 or i < 150 else 150+(i-150) % 30
            key = (idx, ordinal)
            shared = i < 26 or i >= tail or (size == 280 and i in (130, 131, 133))
            ids[key] = (f"{dest if shared else e}:{ordinal}", "opaque")
            table[e].append([key])
    pcm = np.zeros((cursor*edit.SPF, 2), np.float32)
    for i, v in enumerate(cuts.values()):
        pcm[v["start_frame"]*edit.SPF] = i/10
    return table, ids, cuts, pcm


class Ac0917EditorialControl(unittest.TestCase):
    def test_tail_only_coalesces_silent_complete_composites(self):
        sizes, runs, result = edit.aliases(*example(), [], [])
        self.assertEqual([sizes[k] for k in (edit.E4, edit.E3, edit.E8, edit.E9)], [270, 300, 143, 180])
        self.assertEqual(len(result), 267)
        self.assertEqual(sum(x["disposition"] == "RETAIN_DISTINCT_SOUND" for x in runs), 2)
        self.assertEqual(sum(x["disposition"] == "RETAIN_INTERIOR" for x in runs), 2)
        self.assertEqual(result[-1]["target_local"], 159)
        self.assertTrue(all(x["target_local"] < sizes[x["target_event"]] for x in result))

    def test_alias_requires_alpha_not_just_rgb(self):
        table, ids, cuts, pcm = example()
        frame, = table[edit.E8][144]
        ids[frame] = (ids[frame][0], "different mask")
        with self.assertRaises(ValueError):
            edit.aliases(table, ids, cuts, pcm, [], [])

    def test_even_zero_pcm_with_active_clip_or_text_blocks_trim(self):
        t, ids, cuts, pcm = example()
        for frame in (270, 570):
            with self.assertRaisesRegex(ValueError, "nonempty"):
                edit.aliases(t, ids, cuts, pcm, [], [dict(start=frame*1600, end=frame*1600+1)])
            with self.assertRaisesRegex(ValueError, "nonempty"):
                edit.aliases(t, ids, cuts, pcm, [dict(retained=True, new_start=frame, new_end=frame+1)], [])
        pcm[270*1600][0] = 1e-10
        with self.assertRaisesRegex(ValueError, "nonempty"):
            edit.aliases(t, ids, cuts, pcm, [], [])

    def test_only_exact_authored_extension_allowed(self):
        common = dict(event=edit.E7, parent_z2d="parent")
        part = dict(final_frame_hold_frames=7, layers=[
            dict(common, source=dict(global_index=2348, frame_count=300),
                 authored_event_start_frame=0, authored_event_end_frame_inclusive=299)])
        parent = dict(common, mapping_policy="intro_then_scene_loop", scene_start_frame=0,
                      scene_end_frame_inclusive=329, scene_loop_frame=300, active_event_start_frame=0,
                      active_event_end_frame_inclusive=279)
        extra = dict(common, authored_event_start_frame=300, authored_event_end_frame_inclusive=329,
                     source=dict(global_index=2349, frame_count=30), effective_frame_count=0,
                     runtime_load_disposition="LOADABLE_BY_EXACT_NAME")
        tail = edit.authored_tail(part, parent, extra)
        self.assertEqual((tail[0], tail[19], tail[20], tail[-1]), ((2348, 280), (2348, 299),
                                                                  (2349, 0), (2349, 29)))
        for change in (dict(scene_loop_frame=299), dict(active_event_end_frame_inclusive=280),
                       dict(parent_z2d="other")):
            with self.assertRaises(ValueError):
                edit.authored_tail(part, dict(parent, **change), extra)

    def test_no_retiming_inside_a_chapter(self):
        cuts = dict(a=dict(start_frame=0, end_frame_exclusive=4), b=dict(start_frame=4, end_frame_exclusive=8))
        src = np.zeros((8*1600, 2), np.float32)
        src[6401:9601] = .25
        cue = dict(event="b", start=6401, end=9601)
        page = dict(event="b", retained=True, new_start=4, new_end=7)
        with patch.object(edit, "FRAMES", 8):
            _, pcm, (q,), (p,) = edit.recut(cuts, dict(a=3, b=5), src, [cue], [page])
            self.assertEqual((q["start"], q["end"], p["new_start"], p["new_end"]), (4801, 8001, 3, 6))
            self.assertTrue(np.array_equal(pcm[4801:8001], src[6401:9601]))
            self.assertFalse(pcm[-1600:].any())
            with self.assertRaisesRegex(ValueError, "subtitle crossed"):
                edit.recut(cuts, dict(a=3, b=5), src, [], [dict(page, event="a", new_start=2, new_end=4)])
            with self.assertRaisesRegex(ValueError, "clip crossed"):
                edit.recut(cuts, dict(a=3, b=5), src, [dict(event="a", start=1, end=4801)], [])

    def test_saturating_add_not_overwrite(self):
        assets = {7150: np.array([[250, 1, 5]], "u1"), 7154: np.array([[15, 6, 2]], "u1")}
        self.assertEqual(edit.compose([(7150, 0), (7154, 0)], assets).tolist(), [255, 7, 7])
        with self.assertRaises(ValueError):
            edit.compose([(7154, 0), (7150, 0)], assets)

    def test_single_wrong_frame_is_not_averaged_away(self):
        ref = np.zeros((83, 7, 8), "u1")
        y = ref.copy()
        rgb = np.repeat(ref[..., None], 3, axis=-1)
        self.assertEqual(edit.luma_error(rgb, y), 0)
        y[-1] = 9
        with self.assertRaises(ValueError):
            edit.luma_error(rgb, y)

    def test_no_overwrite_or_partial_acceptance(self):
        with TemporaryDirectory() as tmp, patch.object(edit, "build") as build:
            folder = Path(tmp)/edit.OUT
            folder.mkdir()
            sentinel = folder/"SHA256SUMS.txt"
            sentinel.write_bytes(b"not a release")
            for mode in ("save", "verify", "publish"):
                with self.assertRaises(ValueError):
                    edit.run(Path(tmp), mode)
            self.assertEqual(sentinel.read_bytes(), b"not a release")
            build.assert_not_called()
