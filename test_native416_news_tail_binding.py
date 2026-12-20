import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_news_tail_binding as m


class TestOldTailClocks(unittest.TestCase):
    def test_silent_excess_differs_from_collision(self):
        mix = np.ones((9, 2), "f")
        wave = np.ones((5, 2), "f")
        self.assertEqual(m.test_overrun(0, 5, wave, mix, 9)["nonzero"], 0)
        wave[-1] = 0
        self.assertEqual(m.test_overrun(1, 5, wave, mix, 9)["beyond"], 1)
        self.assertEqual(m.test_overrun(1, 5, wave, mix, 9)["both"], 0)
        self.assertEqual(m.test_overrun(2, 5, wave, mix, 9)["both"], 1)
        with self.assertRaises(ValueError):
            m.test_overrun(5, 7, wave, mix, 9)

    def test_controls_detect_shift(self):
        wave = np.random.default_rng(42).standard_normal((12, 2))
        audio = np.vstack([np.zeros((4, 2)), wave, np.zeros((3, 2))])
        score, lag, alt, _ = m.compare(audio, 3, wave, (-1, 0, 1))
        self.assertEqual((lag, alt), (1, 1.))
        self.assertLess(score, alt)
        with self.assertRaises(ValueError):
            m.compare(audio, 0, wave, (-1, 0, 1))
        with self.assertRaises(ValueError):
            m.correlation(wave, wave*0)

    def test_isolation_includes_endpoint_not_next_onset(self):
        t = dict(sample=0, samples=20)
        m.no_others(t, 12, 20, [t, dict(sample=20, samples=4)])
        with self.assertRaises(ValueError):
            m.no_others(t, 12, 20, [t, dict(sample=19, samples=4)])
