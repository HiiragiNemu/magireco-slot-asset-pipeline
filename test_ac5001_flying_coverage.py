from itertools import product
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac5001_flying_coverage as f


class FlyingTests(unittest.TestCase):
    def test_exact_cover_without_mistaking_shared_frames_for_shared_pixels(self):
        groups = (range(1, 3), range(3, 6), range(6, 12))
        maps = [dict(flower=a, person=b, attribute=c) for a, b, c in product(*groups)]
        bg = np.zeros((120, 1, 3, 3), np.uint8)
        alpha = np.full((120, 1, 4), 255, np.uint8)[:, :, :3]
        masks, variants = {}, {}
        for i, group in enumerate(groups):
            for k in group:
                masks[k] = np.zeros_like(alpha[:100])
                masks[k][0, 0, i] = 255
                variants[k] = np.full_like(bg[:100], k)
        f.factor(maps, masks, variants, bg, alpha)
        self.assertEqual(len({x["foreground_signature"] for x in maps}), 36)
        with self.assertRaisesRegex(ValueError, "incomplete variant grid"):
            f.factor(maps[1:]+[maps[1]], masks, variants, bg, alpha)
        masks[3][0, 0, 0] = 1
        with self.assertRaisesRegex(ValueError, "occlusion"):
            f.factor(maps, masks, variants, bg, alpha)
        masks[3][0, 0, 0] = 0
        variants[2] = variants[1]
        with self.assertRaisesRegex(ValueError, "collapsed"):
            f.factor(maps, masks, variants, bg, alpha)

    def test_transparent_sections_have_no_fabricated_visibility(self):
        alpha = np.zeros((100, 1, 4), np.uint8)
        with self.assertRaises(ValueError):
            f.windows(alpha)
        alpha[3:26, 0, 2] = 1
        self.assertEqual(f.windows(alpha), (3, 26))
        alpha[5] = 0
        with self.assertRaises(ValueError):
            f.windows(alpha)

    def test_36_visual_outcomes_do_not_imply_36_different_voices(self):
        events = list(range(36))
        rows = [dict(event=k, request=req, origin=kind, bus=bus, start_sample=start, samples=n,
                     sha256=req, timing="INSIDE_BOUNDS_ONLY") for k in events
                for req, kind, bus, start, n in (("2833", "primary", "VOICE", 52800, 223513),
                                               ("1512", "event", "SE", 0, 390001))]
        f.verify_audio(rows, events)
        for change in (dict(start_sample=0), dict(sha256="different"), dict(event=1), dict(bus="SE")):
            with self.assertRaises(ValueError):
                f.verify_audio([dict(rows[0], **change)]+rows[1:], events)
