from unittest import TestCase

import numpy as np

from tools.frida_runtime_probe import audit_ac5102_caption_layout as layout


def cue(role, start, end):
    return dict(event="A", role=role, request=str(start), slot=role, start=start, end=end, eos=end*1600)


class CaptionTests(TestCase):
    def test_overlap_chain(self):
        pages, pairs = layout.lanes([cue("BUTTON", 45, 80), cue("BODY", 23, 55), cue("BODY", 0, 30)])
        self.assertEqual(["upper", "lower", "upper"], [p["lane"] for p in pages])
        self.assertEqual([True, False], [p["same_slot"] for p in pairs])
        self.assertEqual([30, 55, 80], [p["end"] for p in pages])

    def test_touch_is_not_conflict(self):
        pages, pairs = layout.lanes([cue("BODY", 0, 30), cue("BODY", 30, 60)])
        self.assertEqual(["lower", "lower"], [p["lane"] for p in pages])
        self.assertFalse(pairs)
        with self.assertRaises(ValueError):
            layout.lanes([cue("BODY", i, 30) for i in range(3)])

    def test_disjoint_masks(self):
        upper = np.full((232, 416), 126, dtype="u1")
        lower = upper.copy()
        lower[210, 200] = 220
        upper[170, 200] = 10
        self.assertEqual(layout.combine([lower, upper]), layout.combine([upper, lower]))
        with self.assertRaises(ValueError):
            layout.combine([lower, lower])

    def test_timings_and_gutters(self):
        k = ("upper", 18, "名前：はい！")
        line = layout.dialogue(1, 31, k)
        self.assertIn("0:00:00.03,0:00:01.03", line)
        self.assertEqual(line.replace("(208,", "(416,"), layout.dialogue(1, 31, k, 208))

    def test_uncapped_end_and_no_markup(self):
        z = dict(request="Q", source_sha256="X", first="1600", parent="49600", eos="49601", role="BODY",
                 speaker="p", event="A", slot="8", template_end_exclusive="31", draft_only="True",
                 render_allowed="False")
        rec = dict(request="Q", sha256="X", role="BODY", speaker="p", sites="1", approved="False", ja="あ", zh="啊")
        risk = dict(z, reason="PARENT_END", apply="False")
        names = {"p": {"ja": "a", "zh": "b"}}
        self.assertEqual(32, layout.window(z, rec, names, risk)["end"])
        with self.assertRaises(ValueError):
            layout.window(z, rec, names, {})
        with self.assertRaises(ValueError):
            layout.window(z, dict(rec, zh=r"{\fs1}"), names, risk)
