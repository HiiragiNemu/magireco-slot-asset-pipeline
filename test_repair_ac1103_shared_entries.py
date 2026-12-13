import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from tools.frida_runtime_probe import repair_ac1103_shared_entries as edit


def table():
    total = 0
    rows = []
    for e, n in zip(edit.dual.original.EDITORIAL_ORDER, edit.dual.LENGTHS, strict=True):
        rows.append(dict(event=e, frames=n, old_first=total, start_frame=total))
        total += n
    return rows


class SharedEntryTests(unittest.TestCase):
    def test_account_for_both_sides_even_if_the_run_crosses_titles(self):
        rows = table()
        keys = [(i, i) for i in range(3071)]
        for l, r in ((0, 2), (1, 3)):
            a, b = rows[l]["start_frame"], rows[r]["start_frame"]
            for j in [*range(30), *range(91, rows[l]["frames"])]:
                keys[b+j] = keys[a+j]
        runs = edit.verify_pairs(keys, rows)
        self.assertEqual([x["frames"] for x in runs], [149, 111, 30])
        keys[412+90] = keys[90]
        with self.assertRaisesRegex(ValueError, "shared"):
            edit.verify_pairs(keys, rows)

    def test_reject_unexpected_repeat(self):
        rows = table()
        keys = [(i, i) for i in range(3071)]
        for a, b, n in [(0, 412, 30), (91, 503, 149), (301, 713, 111), (1000, 2000, 40)]:
            keys[b:b+n] = keys[a:a+n]
        with self.assertRaisesRegex(ValueError, "long repeat"):
            edit.verify_pairs(keys, rows)

    def test_overlapping_hold_is_not_two_independent_events(self):
        hits = edit.all_runs([42]*18)
        self.assertEqual(len(hits), 17)
        self.assertEqual(hits[0], dict(left=0, right=1, frames=17, overlaps=True))
        self.assertFalse(hits[8]["overlaps"])

    def test_same_images_different_sound_or_language_not_equal(self):
        frames = np.zeros((4, 2), "u1")
        pcm = np.zeros((edit.SPF*4, 2), "<f4")
        pcm[0] = 1
        cues = dict(ja=[dict(start_ms=33, end_ms=66, text="A")], zh=[dict(start_ms=66, end_ms=100, text="A")])
        self.assertFalse(edit.all_runs(edit.keys_for(frames, pcm, cues)))

    def test_exact_cut_positions_no_invented_chapters(self):
        rows = table()
        cuts = edit.spans(rows)
        self.assertEqual([x["start_frame"] for x in cuts[:5]], [0, 91, 271, 362, 534])
        self.assertEqual(cuts[-1]["end_frame_exclusive"], 2781)
        data = np.arange(3071)
        kept = edit.portions(cuts, data, 1)
        self.assertEqual(list(kept[[90, 91, 270, 271, 361, 362, 533]]), [90, 442, 621, 210, 300, 652, 823])
        self.assertTrue(np.array_equal(kept[534:], data[824:]))
        rows[2]["event"] = rows[1]["event"]
        with self.assertRaises(ValueError):
            edit.spans(rows)

    def test_edit_keeps_every_caption_on_integer_grid(self):
        for ms in (0, 33, 34, 35, 699, 1000, 13733, 15500):
            for step in (1, 30, 31, 61, 290):
                cue = dict(start_ms=ms+20000, end_ms=ms+21000, text="same")
                recut = edit.remap(cue, -step)
                for k in ("start_ms", "end_ms"):
                    self.assertEqual(edit.first(recut[k])+step, edit.first(cue[k]))
                self.assertEqual(recut["text"], "same")

    def test_short_repeat_does_not_justify_deleting_voice(self):
        cue = dict(start_sample=30*edit.SPF-1, samples=5, bus="VOICE", sha256="x", request="8371")
        with self.assertRaisesRegex(ValueError, "voice intersects"):
            edit.effects([cue], {"x": (np.ones((5, 2)), 0)}, 91, 1)
        cue.update(start_sample=90*edit.SPF)
        with self.assertRaisesRegex(ValueError, "voice intersects"):
            edit.effects([cue], {"x": (np.ones((5, 2)), 0)}, 91, 1)
        cue["request"] = "3536"
        mix, bed = edit.effects([cue], {"x": (np.ones((5, 2)), 0)}, 91, 1)
        self.assertEqual(mix.sum(), 10)
        self.assertFalse(bed.any())

    def test_splice_endpoint_and_invalid_input(self):
        original = np.ones((1600, 2), "f")
        pre = np.zeros((480, 2), "f")
        out = edit.blend(original, pre)
        self.assertTrue(original.all())
        self.assertTrue(out[:1121].all())
        self.assertFalse(out[-1].any())
        self.assertTrue((np.diff(out[:, 0]) <= 0).all())
        with self.assertRaises(ValueError):
            edit.blend(original, pre[:-1])
        pre[-1, 0] = np.nan
        with self.assertRaises(ValueError):
            edit.blend(original, pre)

    def test_no_overwrite_or_verify_without_output(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            with self.assertRaisesRegex(ValueError, "missing"):
                edit.run(base, "verify")
            (base/edit.OUT).mkdir()
            with self.assertRaisesRegex(ValueError, "refuse"):
                edit.run(base, "build")
