from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import repair_ac4903_editorial_control as c


class Ac4903Control(unittest.TestCase):
    def test_roulette_group_must_precede_all_its_results(self):
        a, b, d = c.ROULETTE
        order = ["open", a, "result", b, d, "last"]
        rows = [dict(path=f"open|{x}|last") for x in c.ROULETTE]
        self.assertEqual(c.edit_order(order, rows), ["open", a, b, d, "result", "last"])
        with self.assertRaises(ValueError):
            c.edit_order(order, [dict(path=f"result|{d}")])
        with self.assertRaises(ValueError):
            c.edit_order(order[:-2], rows)

    def test_one_bed_requires_identical_samples_and_request(self):
        n = 165*c.SPF
        v = np.zeros((3*n, 2), "f4")
        cuts = {e: dict(start_frame=j*165, end_frame_exclusive=(j+1)*165, number=j+1)
                for j, e in enumerate(c.ROULETTE)}
        cues = [dict(chapter=j+1, request_id=1715, bus="SE", destination_sample=j*n, samples=n,
                     source=dict(sha256="same")) for j in range(3)]
        self.assertEqual(c.shared_bed(cuts, v, cues, [])[0], "same")
        with self.assertRaises(ValueError):
            c.shared_bed(cuts, v, cues, [dict(event=c.R2)])
        with self.assertRaises(ValueError):
            c.shared_bed(cuts, v, [dict(cues[0], request_id=222)]+cues[1:], [])
        v[-1, 1] = .001
        with self.assertRaises(ValueError):
            c.shared_bed(cuts, v, cues, [])

    def test_dont_trim_silent_output_while_caption_or_effect_active(self):
        pcm = np.zeros((20*c.SPF, 2), "f4")
        c.tail_guard(3, 6, 8, 11, 5, pcm, [], [])
        with self.assertRaises(ValueError):
            c.tail_guard(3, 6, 8, 11, 5, pcm, [], [dict(new_start=7, new_end=9)])
        with self.assertRaises(ValueError):
            c.tail_guard(3, 6, 8, 11, 5, pcm, [dict(destination_sample=16*c.SPF-1, samples=1)], [])
        pcm[8*c.SPF, 0] = 1e-9
        with self.assertRaises(ValueError):
            c.tail_guard(3, 6, 8, 11, 5, pcm, [], [])

    def test_reorder_original_text_by_bound_page_number(self):
        with TemporaryDirectory() as temp:
            file = Path(temp)/"pages.ass"
            file.write_text("[Events]\nDialogue: 0,0,0,Default,,0,0,0,,first\n"
                            "Dialogue: 0,0,0,Default,,0,0,0,,second, phrase\n", encoding="utf-8")
            pages = [dict(old_page=2, start_cs=3, end_cs=10), dict(old_page=1, start_cs=10, end_cs=19)]
            text = c.rewrite(file, pages).decode("utf-8-sig").splitlines()
            self.assertIn("0:00:00.03,0:00:00.10", text[1])
            self.assertTrue(text[1].endswith("second, phrase") and text[2].endswith("first"))
            with self.assertRaises(ValueError):
                c.rewrite(file, [pages[0], pages[0]])

    def test_stage_only(self):
        with TemporaryDirectory() as tmp, patch.object(c, "build") as builder:
            (Path(tmp)/c.OUT).mkdir()
            for key in ("save", "promote"):
                with self.assertRaises(ValueError):
                    c.run(Path(tmp), key)
            builder.assert_not_called()
