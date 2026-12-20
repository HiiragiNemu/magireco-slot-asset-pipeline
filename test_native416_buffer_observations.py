import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_buffer_observations as q


class TestBuffers(unittest.TestCase):
    def test_equal_length_does_not_prove_full_pcm(self):
        ref = np.ones((8, 2))*.5
        raw = np.full((8, 2), 16384, dtype="<i2")
        raw[4, 1] = 0
        z = q.compare(ref, 2, raw.tobytes())
        self.assertEqual((z["prefix"], z["mismatched_frames"]), (4, 1))
        self.assertFalse(z["agreement"])
        self.assertEqual(z["buffer_after"], .5)

    def test_channel_layout_and_truncation(self):
        mono = np.ones((4, 2))*.5/np.sqrt(2.0)
        data = np.full(4, 16384, dtype="<i2").tobytes()
        self.assertTrue(q.compare(mono, 1, data)["agreement"])
        for ch, raw in [(2, data), (1, data[:4]), (0, data)]:
            with self.assertRaises(ValueError):
                q.compare(mono, ch, raw)
        mono[2, 0] = 0.
        with self.assertRaises(ValueError):
            q.compare(mono, 1, data)
