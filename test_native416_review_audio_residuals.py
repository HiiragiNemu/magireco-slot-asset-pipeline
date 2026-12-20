import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_review_audio_residuals as r


class ResidualsTest(unittest.TestCase):
    def test_complement_not_adjacent_voice(self):
        pages = [dict(first=2, end=3, part=1, page=5), dict(first=4, end=6, part=2, page=6)]
        self.assertEqual(list(r.uncovered(2000, 10001, pages)), [
            ("LEAD", 2000, 3200, 5), ("GAP", 4800, 6400, 6), ("TAIL", 9600, 10001, 6)])

    def test_covered_without_trailing_audio(self):
        self.assertEqual(list(r.uncovered(0, 23, [dict(first=0, end=5, part=1, page=1)])), [])

    def test_malformed_window(self):
        with self.assertRaises(ValueError):
            list(r.uncovered(0, 1000, [dict(first=0, end=1, part=2, page=1)]))

    def test_two_energy_screens_and_partial(self):
        wave = np.zeros((1441, 2))
        wave[:480] = .006
        wave[960:1440] = .1
        wave[1440] = 1
        win = r.window_power(wave)
        self.assertEqual((win["blocks"], win["active"], win["strong"], win["end_strong"],
                          win["remainder"]), (3, 2, 1, 3, 1))
        self.assertEqual(r.window_power(wave[1440:])["active"], 0)

    def test_bad_pcm(self):
        with self.assertRaises(ValueError):
            r.window_power(np.full((480, 2), np.nan))
