import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_tail_signal as m


class TestPostCutSignal(unittest.TestCase):
    def test_silent_padding_and_last_stereo_time(self):
        pcm = np.zeros((m.SPF*2, 2), "<f4")
        self.assertIsNone(m.support(pcm, 2)["signal_end"])
        pcm[-1, :] = [1e-8, -1e-8]
        hit = m.support(pcm, 2)
        self.assertEqual((hit["signal_first"], hit["signal_end"], hit["signal_frames"], hit["signal_samples"]),
                         (len(pcm)-1, len(pcm), 1, 1))
        pcm[0, 0] = np.nan
        with self.assertRaises(ValueError):
            m.support(pcm, 2)

    def test_opacity_bounds_include_negative_luma(self):
        y = np.array([[8, 24], [8, 24], [8, 24]], np.uint8)
        mask = np.array([[0, 0], [255, 255], [0, 255]], np.uint8)
        vals = m.black_interval(y, mask, y)
        self.assertEqual([(v["black_min"], v["black_max"]) for v in vals], [(16, 16), (16, 16), (12, 20)])
        y.fill(84)
        self.assertEqual(m.black_interval(y, mask, y)[1]["black_error"], 68)

    def test_wrong_picture_breaks_margin_not_subtitle(self):
        y = np.zeros((2, m.Y), np.uint8)
        y[1, :] = 64
        out = y.copy()
        out[:, 416*192:] = 255
        self.assertEqual(m.compare(y, out)["ambiguous_strong_steps"], 0)
        self.assertEqual(m.compare(y, out[::-1])["ambiguous_strong_steps"], 1)

    def test_repeated_frame_is_not_source_completion(self):
        segment = dict(first="1", end="2", source_index="0", next_index="1", step="1")
        with self.assertRaisesRegex(ValueError, "held, reused"):
            m.check_section(segment, [{}, {"picture_pair": "X"}], ["X"], None, {"X": 2})
