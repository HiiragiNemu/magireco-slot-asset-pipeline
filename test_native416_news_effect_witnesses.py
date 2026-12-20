import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_news_effect_witnesses as audit


class NewsEffectWitnesses(unittest.TestCase):
    def test_opening_is_not_a_77_frame_embedding(self):
        intro = list(range(20))
        standalone = intro+[19]*57
        self.assertEqual(audit.partition(intro+[35], [35], standalone), 1)
        for prefix in (standalone, intro[::-1]):
            with self.assertRaises(ValueError):
                audit.partition(prefix+[35], [35], standalone)

    def test_voice_alias_needs_exact_clock_and_samples(self):
        v = dict(sha256="x", bus="VOICE", start_sample=1600, samples=900, granule=900)
        left = {"10390": {}, "v": dict(v, start_sample=33600)}
        audit.clocks_match(left, {"v": v}, "v")
        for item in (dict(bus="BGM"), dict(samples=899), dict(start_sample=1599), dict(sha256="y")):
            with self.assertRaises(ValueError):
                audit.clocks_match(left, {"v": v | item}, "v")

    def test_measured_delay_must_beat_the_competitor(self):
        wave = np.random.default_rng(42).standard_normal((3000, 2)).astype("f")
        mix = np.zeros((5000, 2), dtype="f")
        mix[640:3640] = .47*wave
        stats = audit.compare_offsets(mix, {"fx": (640, wave)}, "fx", -640)
        self.assertAlmostEqual(stats["gain"], .47, places=4)
        for pos, delay in ((0, 640), (640, 0), (640, -641)):
            with self.assertRaises(ValueError):
                audit.compare_offsets(mix, {"fx": (pos, wave)}, "fx", delay)


if __name__ == "__main__":
    unittest.main()
