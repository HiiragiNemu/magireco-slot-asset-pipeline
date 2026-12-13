from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import repair_ac1102_ranch_recut as edit


def previous():
    rows = []
    total = 0
    for i, n in zip((1, 9, 10, 11, 2, 3, 4, 5, 8, 6, 7, 12, 13, 14, 15),
                    (210, 201, 210, 201, 250, 209, 235, 489, 495, 158, 410, 96, 132, 260, 535), strict=True):
        rows.append(dict(event=f"ac1102_{i:03}", start_frame=total, end_frame_exclusive=total+n))
        total += n
    return rows


class RanchEditTests(unittest.TestCase):
    def setUp(self):
        self.cut = edit.edits_for(previous())

    def test_exact_route_boundaries_and_fifth_entry(self):
        self.assertEqual([x["frames"] for x in self.cut],
                         [80, 210, 80, 201, 250, 96, 132, 209, 235, 176, 495, 158, 410, 260, 535])
        self.assertEqual(self.cut[-1]["end_frame_exclusive"], 3527)
        rows = [dict(row=i, events="ac1102_012|ac1102_013|ac1102_005|ac1102_007",
                     v23_forward="False") for i in range(31)]
        self.assertEqual(edit.forward(rows, self.cut)[0]["chapters"], "6|7|10|13")
        with self.assertRaisesRegex(ValueError, "backwards"):
            edit.forward(rows, previous())
        with self.assertRaisesRegex(ValueError, "incomplete"):
            edit.forward(rows[:-1], self.cut)

    def test_last_frame_and_one_frame_past_loop_not_lost(self):
        m = edit.address_map(self.cut)
        self.assertEqual((len(m), len({x["new"] for x in m})), (4091, 3527))
        for l, r, n in [(80, 491, 130), (290, 701, 121), (1692, 2186, 313)]:
            self.assertEqual(m[l-1]["picture_from"], l-1)
            self.assertEqual([x["new"] for x in m[l:l+n]], [x["new"] for x in m[r:r+n]])
        self.assertEqual(m[2499]["picture_from"], 2499)
        self.assertEqual(m[4090]["new"], 3526)

    def test_never_trim_unexpected_source_length(self):
        rows = previous()
        rows[7]["end_frame_exclusive"] += 1
        with self.assertRaisesRegex(ValueError, "alias span"):
            edit.edits_for(rows)
        with self.assertRaisesRegex(ValueError, "event inventory"):
            edit.edits_for(rows[:-1])
        self.cut[1]["old_first"] -= 1
        with self.assertRaisesRegex(ValueError, "bad mapping"):
            edit.address_map(self.cut)

    def test_only_last_ten_ms_of_effect_are_faded(self):
        bed = np.ones((1600, 2), dtype="<f4")
        edit.fade_effect(bed)
        self.assertTrue((bed[:1121] == 1).all())
        self.assertTrue((bed[-1] == 0).all())
        self.assertTrue((np.diff(bed[:, 0]) <= 0).all())
        with self.assertRaisesRegex(ValueError, "invalid bed"):
            edit.fade_effect(bed[:479])

    def test_srt_alias_requires_both_languages_and_same_window(self):
        pages = [dict(event=e, start=a+69, end=a+129, requests="4024")
                 for e, a in (("ac1102_001", 0), ("ac1102_010", 411))]
        text = {lang: [dict(text="1"), dict(text="1")] for lang in ("ja", "zh")}
        text["ja"][1]["text"] = "variant"
        with self.assertRaisesRegex(ValueError, "caption alias drift"):
            edit.move_pages(pages, text, self.cut)
        text["ja"][1]["text"] = "1"
        pages[1]["start"] += 1
        with self.assertRaisesRegex(ValueError, "caption alias drift"):
            edit.move_pages(pages, text, self.cut)

    def test_illegal_audio_or_subtitle_change_after_cut(self):
        m = edit.address_map(self.cut)
        after = [(k, k, ()) for k in range(3527)]
        before = [after[x["new"]] for x in m]
        for i in [*range(69, 80), *range(279, 290)]:
            before[i] = (before[i][0], 10000, ("ja",))
        edit.compare_keys(m, before, after)
        after[m[1691]["new"]] = (before[1691][0], 0, ())
        with self.assertRaisesRegex(ValueError, "unplanned"):
            edit.compare_keys(m, before, after)
        after[m[1691]["new"]] = before[1691]
        before[2186] = (23, 0, ())
        with self.assertRaisesRegex(ValueError, "incorrect picture alias"):
            edit.compare_keys(m, before, after)

    def test_immutable_root_and_no_partial_publication(self):
        with TemporaryDirectory() as d, patch.object(edit, "plan") as plan, patch.object(edit, "finish") as finish:
            root = Path(d)
            with self.assertRaisesRegex(ValueError, "missing output"):
                edit.run(root, "verify")
            finish.side_effect = ValueError("device mismatch")
            with self.assertRaisesRegex(ValueError, "device mismatch"):
                edit.run(root, "build")
            self.assertEqual(list(root.iterdir()), [])
            (root/edit.OUT).mkdir()
            with self.assertRaisesRegex(ValueError, "refuse overwrite"):
                edit.run(root, "build")
            plan.assert_called_once_with(root)
