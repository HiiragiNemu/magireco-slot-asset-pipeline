import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_story_exits as ex


class TestStoryExits(unittest.TestCase):
    def test_stops_match_even_if_reversed(self):
        a = dict(request="68", operation="STOP_CHANNEL", sound_order="1", nominal_slots_1="3",
                 delay_ms="0", raw_w1="0")
        b = a | dict(request="75", operation="STOP_MASK", sound_order="0", nominal_slots_1="8|9|10|22|23|24")
        stops, order = ex.stop_slots([a, b])
        self.assertEqual(order, "75;68")
        self.assertEqual((stops[3], stops[8]), ("68", "75"))
        for bad in ([a], [a, a], [a, b | dict(delay_ms="1")], [a, b | dict(nominal_slots_1="8")]):
            with self.assertRaises(ValueError):
                ex.stop_slots(bad)

    def test_original_frame_origin_matters(self):
        chapter = dict(event="chapter", start_frame=10, end_frame_exclusive=14)
        track = dict(event="chapter", first=1, sample=17600, samples=4800, end_sample=22400)
        self.assertEqual(ex.margin(track, chapter), 0)
        track["local_frame"] = track.pop("first")
        self.assertEqual(ex.margin(track, chapter), 0)
        for change in (dict(sample=1600), dict(event="other"), dict(end_sample=22401),
                       dict(samples=4801, end_sample=22401)):
            with self.assertRaises(ValueError):
                ex.margin(track | change, chapter)

    def test_padding_is_not_presentation_time(self):
        pcm = np.zeros((40, 2), dtype="<f4")
        pcm[0] = 1
        pcm[30:] = 1
        self.assertEqual(ex.boundary(pcm, 30, 10), ex.boundary(pcm[:30], 30, 10))
        for tick in (10, 19, 20, 29):
            with self.subTest(tick=tick), self.assertRaisesRegex(ValueError, "nonzero ending"):
                wrong = pcm.copy()
                wrong[tick, 1] = 1e-10
                ex.boundary(wrong, 30, 10)

    def test_empty_or_corrupt_track(self):
        for pcm in (np.zeros((30, 2)), np.zeros((29, 2)), np.ones((1054, 2)), np.full((30, 2), np.nan)):
            with self.assertRaisesRegex(ValueError, "invalid decode"):
                ex.boundary(pcm, 30, 10)


if __name__ == "__main__":
    unittest.main()
