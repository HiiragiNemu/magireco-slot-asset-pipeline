import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_fifo_review as audit


class TestFifoReview(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(42)
        self.t, self.a, self.b = rng.normal(size=(3, 3000, 2)).astype(np.float32)
        self.mix = self.a*.5+self.b*.4

    def detect(self, mix):
        return audit.fit(mix, 500, 3000, (0, self.t), [(0, self.a), (0, self.b)], 320)

    def test_compare_two_clocks_with_nuisance(self):
        fit = self.detect(self.mix+.6*self.t)
        self.assertAlmostEqual(fit["gain"], .6, places=5)
        self.assertAlmostEqual(fit["alternative_gain"], 0, places=5)
        self.assertAlmostEqual(fit["negative_gain"], 0, places=5)
        self.mix[320:] += self.t[:-320]*.6
        alt = self.detect(self.mix)
        self.assertAlmostEqual(alt["gain"], 0, places=5)
        self.assertAlmostEqual(alt["alternative_gain"], .6, places=5)

    def test_no_result_in_companions(self):
        self.assertAlmostEqual(self.detect(self.mix)["gain"], 0, places=5)

    def test_absolute_chapter_and_clipped_companion(self):
        y = self.t*.25
        y[500:900] += self.a[:400]
        out = audit.measurements(np.vstack((self.a[:1600], y)), 1, 4600, (0, self.t),
                                 [(500, self.a[:400])], [("late", 400, 2000)])
        self.assertEqual(out["late_sample"], 2000)
        self.assertEqual(out["late_end_exclusive"], 3600)
        self.assertAlmostEqual(out["late_gain"], .25, places=5)

    def test_invalid_or_identical_reference(self):
        for start, end, pos in ((-1, 500, 0), (0, 3001, 0), (0, 2000, 1), (0, 2000, -1)):
            with self.assertRaises(ValueError):
                audit.fit(self.mix, start, end, (pos, self.t), [(0, self.b)])
        with self.assertRaises(ValueError):
            audit.fit(self.mix, 0, 3000, (0, self.a), [(0, self.a)])

    def test_both_intervals_must_fit_one_copy(self):
        stats = dict(early_cosine=.98, early_gain=.37, late_cosine=.97, late_gain=.38)
        self.assertTrue(audit.single_gain(stats, .38))
        self.assertFalse(audit.single_gain(stats, .19))
        for key, v in (("early_cosine", .89), ("late_gain", .76), ("early_gain", 0)):
            self.assertFalse(audit.single_gain({**stats, key: v}, .38))

    def test_missing_and_different_tracks_rejected_before_decode(self):
        bound = [dict(edition=k, aac_sha256=k) for k in ("none", "ja", "zh")]
        for group in (bound, bound[:1], bound[:1]*3):
            with self.assertRaises(ValueError):
                audit.shared_aac({}, group, [])
