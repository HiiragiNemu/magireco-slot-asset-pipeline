import struct
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac7210_title_clock as clock


class RocketTitle(unittest.TestCase):
    def test_empty_slot_requires_explicit_empty_2d_binding(self):
        def sample(kind, count, empty):
            blob = struct.pack("<I4s2I9i", kind, b"\x02a\0\0", 123, 456, -1, -1, 0, 0, 0, 256, count, 0, 0)
            return clock.proj.container(clock.proj.nodes.Reader(blob, 0), kind, empty_2d=empty)
        self.assertEqual(sample(8, 0, True), ("a", (123, 456), 0))
        for args in [(38, 0, True), (8, 0, False), (8, 1, True), (8, -1, True), (8, 4, False)]:
            with self.assertRaises(ValueError):
                sample(*args)

    def test_title_fades_by_parent_time_not_by_loop_or_child(self):
        seq = [None]*10+list(range(165))+list(range(75, 155))
        op = dict(parameter_id=19, value_type=2, reference_flag=0, load_flags=[0]*3, key_count=2,
                  keys=[dict(curve_type=1, value=1., time=80.), dict(curve_type=1, value=0., time=90.)])
        w = clock.title_clock(seq, op)
        self.assertEqual([w[i] for i in (80, 85, 89, 90, 175)], [1., .5, .1, 0., 0.])
        self.assertEqual(seq[85], seq[175])
        with self.assertRaises(ValueError):
            clock.title_clock(seq[:175]+list(range(80)), op)
        op["keys"][0]["time"] = 79
        with self.assertRaises(ValueError):
            clock.title_clock(seq, op)

    def test_audio_may_outlast_visual_or_primary_independently(self):
        w = np.zeros((52000, 2), dtype=np.float32)
        w[49000, 0] = .01
        w[50000, 1] = 1e-25
        a, b = clock.tail(25, w), clock.tail(40, w)
        self.assertEqual((a["picture_past_primary"], a["signal_beyond_primary"]), (5, 10001))
        self.assertEqual((b["picture_past_primary"], b["signal_beyond_primary"]), (0, 0))
        self.assertEqual(a["signal_beyond_visual"], 2001)
        self.assertEqual(b["signal_beyond_visual"], 2001)

    def test_bad_or_empty_audio_is_not_a_clean_exit(self):
        for wave in [np.zeros((4, 2)), np.ones((6, 1)), np.full((5, 2), np.nan)]:
            with self.assertRaises(ValueError):
                clock.tail(0, wave)
        with self.assertRaises(ValueError):
            clock.tail(-1, np.ones((2, 2)))
