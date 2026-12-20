from pathlib import Path
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_held_glyphs as g


class HeldCaptionSources(unittest.TestCase):
    def plate(self):
        mask = np.full((232, 832), 126, "u1")
        mask[201:220, 260:376] = 220
        return mask[:, 208:624].copy(), mask, mask.copy()

    def test_fill_outline_and_faint_fringe_are_not_interchangeable(self):
        native, wide, dark = self.plate()
        self.assertEqual(g.measure(native, wide, dark)["clip"], "INSIDE")
        wide[200, 207] = dark[200, 207] = 18
        self.assertEqual(g.measure(native, wide, dark)["clip"], "OUTLINE")
        wide[200, 207] = 22
        self.assertEqual(g.measure(native, wide, dark)["clip"], "FILL_EDGE")
        wide[200, 207] = 230
        self.assertEqual(g.measure(native, wide, dark)["clip"], "CORE")

    def test_new_layout_must_reproduce_the_native_centre(self):
        native, wide, dark = self.plate()
        wide[140, 400] += 1
        with self.assertRaisesRegex(ValueError, "changed scale"):
            g.measure(native, wide, dark)
        _, wide, dark = self.plate()
        wide[200, 0] = 30
        with self.assertRaisesRegex(ValueError, "probe bound"):
            g.measure(native, wide, dark)

    def test_fail_closed_on_unexpected_probe_name(self):
        with self.assertRaisesRegex(ValueError, "unsafe ASS"):
            g.reference(Path("unused"), [3], Path("ac0917_draft_ja.ass"), False)

    def test_join_by_occurrence_instead_of_same_request(self):
        src = [dict(request="4095", event=str(i), page=i+1, rendered_start=i, rendered_end=i+2,
                    recording="A", ja="ok", zh="ok") for i in range(20)]
        dst = [dict(z, new_start=i*2, new_end=i*2+2) for i, z in enumerate(src)]
        audio = [dict(z, start=i*3200, end=i*3200+2000, source="A") for i, z in enumerate(src)]
        before, after = g.mapped_pages(24, src, dst, audio)
        self.assertEqual((before[5]["first"], after[5]["first"]), (5, 10))
        dst[5]["page"] = 2
        with self.assertRaisesRegex(ValueError, "occurrence"):
            g.mapped_pages(24, src, dst, audio)
        dst[5]["page"] = 6
        audio[5]["source"] = "B"
        with self.assertRaisesRegex(ValueError, "audio identity"):
            g.mapped_pages(24, src, dst, audio)
