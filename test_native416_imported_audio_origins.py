import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_imported_audio_origins as ar


class RouteOrigins(unittest.TestCase):
    def test_exact_import_interval_not_just_file(self):
        track = np.arange(30, dtype="<f4").reshape(-1, 2)
        row = dict(offset=4, samples=7, pcm=ar.sha(track[4:11]))
        ar.source_range(row, track, 4, 7)
        for start, n in ((4, 8), (3, 7), (-1, 5), (10, 7)):
            with self.assertRaises(ValueError):
                ar.source_range(row, track, start, n)
        track[10, 0] += 1
        with self.assertRaises(ValueError):
            ar.source_range(row, track, 4, 7)

    def test_preserve_entire_previous_mix(self):
        before = np.zeros((500, 2), "<f4")
        after = before.copy()
        after[5:244] = .125
        self.assertEqual(ar.assess(before, after, 5), (239, .125))
        for index in (4, 244):
            test = after.copy()
            test[index] = .375
            with self.assertRaisesRegex(ValueError, "outside"):
                ar.assess(before, test, 5)
        before[7] = .01
        with self.assertRaises(ValueError):
            ar.assess(before, after, 5)

    def test_reject_short_scene_or_negative_offset(self):
        wave = np.ones((100, 2), "<f4")
        for layers, n in (([(0, wave)], 338), ([(-1, wave)], 500), ([], 600)):
            with self.assertRaises(ValueError):
                ar.mix_tail(layers, n)

    def test_flush_delayed_last_impulse(self):
        wave = np.zeros((500, 2), "<f4")
        wave[-1] = (.25, -.25)
        end, after = ar.mix_tail([(12, wave)], 800)
        self.assertEqual(end, 512)
        self.assertEqual(np.flatnonzero(after.any(axis=1)).tolist(), [end+238])
        self.assertEqual(ar.assess(np.zeros_like(after), after, end)[0], 1)


if __name__ == "__main__":
    unittest.main()
