import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac5102_voice_boundaries as q


class TestVoiceBounds(unittest.TestCase):
    def test_mask_exception_does_not_stop_slot_three(self):
        x = dict(operation="STOP_MASK", mask="0x1000003f8", parent="73", slots="4|5|6|7|8|9|10|33")
        self.assertNotIn(3, q.stop_slots(x))
        with self.assertRaises(ValueError):
            q.stop_slots(dict(x, parent="72"))
        with self.assertRaises(ValueError):
            q.stop_slots(dict(x, slots="4|5|6|7|8|9|10"))

    def test_exact_or_one_frame_past(self):
        self.assertEqual(q.bound(56, 6, [56*1600]), (0, 0, 56))
        self.assertEqual(q.bound(56, 6, [56*1600+1]), (1, 1, 62))
        self.assertEqual(q.bound(56, 6, [62*1600]), (6, 1, 62))
        self.assertEqual(q.bound(56, 6, [24000+171863]), (67, 12, 128))
        for bad in ((56, 57, [1]), (10, 0, [1]), (10, 5, []), (10, 5, [-1])):
            with self.assertRaises(ValueError):
                q.bound(*bad)

    def test_do_not_silence_incomplete_blocks(self):
        ref = np.ones((1000, 2), dtype="f4")
        loss = q.loss(ref, 900)
        self.assertEqual(loss, dict(loud_10ms=0, energy=.1, missing=100, peak=1.))
        self.assertEqual(q.loss(ref, 520)["loud_10ms"], 1)
        self.assertEqual(q.loss(ref, 1000)["energy"], 0.)
        with self.assertRaises(ValueError):
            q.loss(ref, 1001)
        with self.assertRaises(ValueError):
            q.loss(ref*0, 500)

    def test_voice_is_not_the_longest_constraint(self):
        voice = 24000+70930
        self.assertEqual(q.bound(56, 6, [voice])[2], 62)
        self.assertEqual(q.bound(56, 6, [voice-1600, 240001])[2], 152)
        self.assertEqual(q.bound(56, 6, [voice, 240001, 247746])[2], 158)
