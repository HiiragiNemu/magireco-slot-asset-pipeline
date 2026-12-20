import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_effect_overlap as fit


class SignalTest(unittest.TestCase):
    def test_signed_lag_and_channel_order(self):
        a = np.eye(2)
        b = np.concatenate((np.zeros((3, 2)), a))
        self.assertEqual(fit.fit(b, a, 3)["best_lag"], 3)
        self.assertEqual(fit.fit(a, b, -3)["nominal_score"], 1.)
        self.assertEqual(fit.fit(a, b, -3)["best_lag"], -3)
        self.assertEqual(fit.fit(a, b, 5)["overlap"], 0)

    def test_no_gain_or_identity_inference(self):
        signal = np.eye(2)
        x = fit.fit(signal, -signal*.75, 0)
        self.assertEqual(x["best_score"], -1.)
        self.assertFalse(x["same_pcm"])

    def test_silence_is_not_a_match(self):
        with self.assertRaisesRegex(ValueError, "silent"):
            fit.fit(np.zeros((10, 2)), np.eye(2), 0)

    def test_windows_do_not_reset_the_lag_or_pad_the_tail(self):
        a = np.ones((5, 2))
        tests = fit.windows(a, a, -1, 3)
        self.assertEqual(len(tests), 1)
        self.assertEqual((tests[0]["first_a"], tests[0]["first_b"]), (0, 1))
