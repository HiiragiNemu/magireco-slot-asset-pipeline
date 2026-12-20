import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_review_tail_recurrence as ar


class TailCheck(unittest.TestCase):
    def setUp(self):
        self.x = np.random.default_rng(42).standard_normal((48000, 2))

    def test_exact_echo(self):
        self.x[32000:44000] = self.x[15000:27000]*.25
        row = ar.probe(self.x, 32000)
        self.assertTrue(row["recurrence"])
        self.assertEqual(row["lag"], 17000)
        self.assertEqual(row["heldout_lag"], 17000)
        self.assertAlmostEqual(row["level_delta_db"], -12.041, 3)

    def test_no_self_match_or_overlapping_references(self):
        self.x[32000:40000] = self.x[24000:32000]*.1
        self.x[40000:] = self.x[32000:40000]*.1
        row = ar.probe(self.x, 32000)
        self.assertGreaterEqual(row["lag"], 12000)
        self.assertFalse(row["recurrence"])

    def test_separate_check_rejects_bad_second_half(self):
        self.x[32000:38000] = self.x[0:6000]*.2
        self.x[38000:44000] = self.x[16000:22000]*.2
        row = ar.probe(self.x, 32000)
        self.assertGreater(row["correlation"], .999)
        self.assertNotEqual(row["lag"], row["heldout_lag"])
        self.assertFalse(row["recurrence"])

    def test_equal_level_and_silence_do_not_qualify(self):
        self.x[32000:44000] = self.x[15000:27000]
        self.assertFalse(ar.probe(self.x, 32000)["recurrence"])
        self.x.fill(0.)
        self.assertFalse(ar.probe(self.x, 32000)["recurrence"])

    def test_fft_bounds_and_channel_order(self):
        x = self.x[:500]
        corr = ar.scores(x, 350, 50, 200)
        for k in (0, 3, 54, 80, 200):
            a, b = x[350:400], x[350-k:400-k]
            self.assertAlmostEqual(corr[k], (a*b).sum()/np.linalg.norm(a)/np.linalg.norm(b), 10)
        with self.assertRaises(ValueError):
            ar.probe(x, 480)


if __name__ == "__main__":
    unittest.main()
