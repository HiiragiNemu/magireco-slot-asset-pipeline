import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac1101_secondary_scope as sound


class CatEffectsTest(unittest.TestCase):
    def setUp(self):
        parts = [
            dict(kind="forced_direction_load_resource", filename="anten.z2d"),
            dict(kind="forced_z2d_sound_callback", callback=dict(
                function_name="reqSound", exec_frame=0, arg_count=1, args=[dict(value_string="se")])),
            dict(kind="forced_sound_code_lookup", code_name="se", request_id=1040),
            dict(kind="forced_sound_play", code_name="se"),
        ]
        self.log = [dict(x, forced_event_label="other", forced_event_code="AA", thread_id=2,
                         forced_event_request_id=3, forced_event_relative_ms=n, unix_ms=90+n)
                    for n, x in enumerate(parts)]

    def check_log(self, log):
        return sound.chain(log, "other", "AA", "anten", 1040, "se")

    def test_requires_full_matching_chain(self):
        self.assertEqual(self.check_log(self.log), ([1, 2, 3, 4], [0, 1, 2, 3]))
        for fragment in (self.log[:-1], self.log+[self.log[0]], self.log[::-1]):
            with self.assertRaises(ValueError):
                self.check_log(fragment)

    def test_no_cross_event_or_clock_merge(self):
        for changed in ({"forced_event_code": "BB"}, {"thread_id": 5}, {"unix_ms": 850}):
            with self.assertRaisesRegex(ValueError, "mixed"):
                self.check_log([*self.log[:3], dict(self.log[3], **changed)])

    def test_silence_is_not_overlap(self):
        wave = np.ones((5, 2))
        other = np.zeros((8, 2))
        other[0:2, :] = 1
        self.assertEqual(sound.hit_counts(3, wave, 0, other), (5, 0))
        other[7, 1] = 1
        self.assertEqual(sound.hit_counts(3, wave, 0, other), (5, 1))
        with self.assertRaisesRegex(ValueError, "empty"):
            sound.hit_counts(8, wave, 0, other)

    def test_stop_mask_is_not_a_global_stop(self):
        w = [0]*24
        w[0], w[2], w[20], w[21] = 128, 0x40000002, 75, 0xffffffff
        row = dict(event="e", request="75", command_index="0",
                   **{k: str(v) for k, v in sound.cmd.decode_operation(w, 75).items()})
        self.assertEqual(sound.root_ops([row], {75: [w]}, "e", 5), ["75:STOP_MASK"])
        with self.assertRaisesRegex(ValueError, "policy"):
            sound.root_ops([row], {75: [w]}, "e", 8)
