import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_cycle_audio as cycle


class CycleAudioTest(unittest.TestCase):
    def test_both_channels_are_one_time(self):
        a = np.zeros((3, 2), dtype="<f4")
        b = a.copy()
        b[0] = 1, 2
        b[2, 1] = -1
        self.assertEqual(2, cycle.differing(a, b))
        self.assertEqual(0, cycle.differing(a, a))

    def test_trailing_silence_not_internal_zeros(self):
        data = np.zeros((3*cycle.SPF, 2), dtype="<f4")
        self.assertEqual(3, cycle.tail(data)["silent_whole_frames"])
        data[cycle.SPF-1, 0] = 0.000001
        self.assertEqual(2, cycle.tail(data)["silent_whole_frames"])
        data[cycle.SPF, 1] = 0.000001
        x = cycle.tail(data)
        self.assertEqual((2, cycle.SPF+1, 1), (x["nonzero"], x["last_exclusive"], x["silent_whole_frames"]))

    def test_invalid_is_not_silence(self):
        a = np.zeros((2, 2))
        for bad in (a[:, :1], a[:0], a+np.nan):
            with self.assertRaises(ValueError):
                cycle.tail(bad)
            with self.assertRaises(ValueError):
                cycle.differing(a, bad)


if __name__ == "__main__":
    unittest.main()
