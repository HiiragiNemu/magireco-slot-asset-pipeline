import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_first_watch_pages as pg


class FirstWatchPages(unittest.TestCase):
    def test_source_time_before_cut(self):
        # v27, route 52: the first instant is not exactly representable.
        c = dict(start_ms=13800, end_ms=15498, text="two\nlines")
        z, = pg.project([c], "source", "hash", 409, 650, 1855, True)
        self.assertEqual((z["first"], z["end"], z["source_frame"]), (1861, 1911, 415))
        self.assertEqual(pg.visible(13800, False), 414)
        self.assertEqual(pg.visible(16567, True), 498)

    def test_exclude_neighbors_but_do_not_drop_a_straddling_page(self):
        sides = [dict(start_ms=0, end_ms=1000, text="a"), dict(start_ms=2000, end_ms=3000, text="b")]
        self.assertEqual(pg.project(sides, "s", "h", 30, 60, 10, False), [])
        with self.assertRaisesRegex(ValueError, "clipped"):
            pg.project(sides, "s", "h", 29, 60, 10, False)
        with self.assertRaisesRegex(ValueError, "clipped"):
            pg.project(sides, "s", "h", 30, 61, 10, False)

    def test_premia_uses_voice_window_not_short_glyph(self):
        z, = pg.project([dict(start_ms=200, end_ms=2156, text="test")], "proof", "h", 0, 180, 3237, False)
        self.assertEqual((z["first"], z["end"]), (3243, 3302))

    def test_measure_weak_glyph_and_offscreen_pixel(self):
        wide = np.full((232, 416+pg.PAD*2), 126, "u1")
        centre = wide[:, pg.PAD:-pg.PAD]
        with self.assertRaisesRegex(ValueError, "empty"):
            pg.measure(centre, wide)
        wide[200, pg.PAD-1:pg.PAD+2] = [16, 20, 147]
        z = pg.measure(centre, wide)
        self.assertEqual((z["x0"], z["x1"], z["lost"], z["bright"]), (-1, 2, 1, 0))
        with self.assertRaisesRegex(ValueError, "scale"):
            pg.measure(np.roll(centre, 1, 1), wide)

    def test_same_margins_and_clock_for_both_probe_widths(self):
        style = dict(font_family="Noto Sans SC", primary_colour="w", outline_colour="b", border_style=1,
                     outline=2, shadow=0, margin_v=11, margin_lr=10)
        ordinary, wide = [pg.filter_spec(style, 15, ".", p) for p in (0, pg.PAD)]
        self.assertIn("MarginL=10,MarginR=10", ordinary)
        self.assertIn("MarginL=106,MarginR=106", wide)
        self.assertIn("PlayResX=576,PlayResY=288", wide)
        self.assertIn("setpts=N*1000+1", ordinary)
        with self.assertRaisesRegex(ValueError, "layout"):
            pg.filter_spec(style, 20, ".", 0)
