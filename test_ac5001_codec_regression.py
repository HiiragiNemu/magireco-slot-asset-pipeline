import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac5001_codec_regression as c


class CodecClockTests(unittest.TestCase):
    def test_scope_is_a_timed_catalog_not_a_36_route_playlist(self):
        idx = np.tile(np.r_[np.arange(c.EDGE), np.arange(211, 310)], (36, 1))
        for n in range(c.N-c.EDGE):
            idx[1+n//63, 71+n%63] = c.EDGE+n
        a, b = c.testclock(idx)
        self.assertEqual(a["end_frame_exclusive"], b["start_frame"])
        self.assertEqual(b["end_frame_exclusive"], c.N)
        broken = idx.copy()
        broken[-1, -1] = 310
        with self.assertRaisesRegex(ValueError, "unmapped"):
            c.testclock(broken)
        broken = idx.copy()
        broken[-1, 66] = 331
        with self.assertRaisesRegex(ValueError, "outside window"):
            c.testclock(broken)
        broken = idx.copy()
        broken[-1, 72] = 331
        with self.assertRaisesRegex(ValueError, "cross-clock"):
            c.testclock(broken)

    def test_protect_fade_in_shared_and_alternative_intervals_only(self):
        idx = np.tile(np.arange(c.EDGE), (2, 1))
        idx[1, 115:121] = np.arange(342, 348)
        opts = c.protective_zones(idx)
        self.assertEqual(opts[-1], "fast-pskip=0:zones=85,88,q=1/115,120,q=1/129,133,q=1/154,330,q=1/342,347,q=1")
        idx[1, 115] = c.N
        with self.assertRaisesRegex(ValueError, "protective"):
            c.protective_zones(idx)

    def test_compression_noise_cannot_masquerade_as_preserved_contrast(self):
        # Only the first sample changes in the input. Noise elsewhere is irrelevant.
        src = np.array([[0, 0], [1, 0]], np.uint8)
        test = src.copy()
        test[1, 1] = 255
        ids = np.zeros((2, 134), int)
        ids[1, 117] = 1
        pair, = c.distinguish(src, test, ids)
        self.assertEqual((pair["frame"], pair["threshold"], pair["measured"]), (117, 1, 1))
        self.assertTrue(pair["retained"])
        test[1, 0] = 0
        pair, = c.distinguish(src, test, ids)
        self.assertFalse(pair["retained"])
        pair, = c.distinguish(src, src[::-1], ids)
        self.assertEqual(pair["signed_contrast"], -1)
        self.assertFalse(pair["retained"])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            c.distinguish(np.zeros_like(src), test, ids)

    def test_captions_do_not_claim_audio_tail_or_override_the_trigger(self):
        wave = np.zeros((223513, 2), np.float32)
        wave[:21*2400] = .2
        wave[21*2400:] = .01
        cues = c.subtitle(wave)
        for lang in ("ja", "zh"):
            row, = cues[lang]
            self.assertEqual((row["start_ms"], row["end_ms"]), (1100, 2200))
        wave[30*2400:31*2400] = .4
        with self.assertRaisesRegex(ValueError, "tail"):
            c.subtitle(wave)
        with self.assertRaisesRegex(ValueError, "tail"):
            c.subtitle(np.zeros_like(wave))
