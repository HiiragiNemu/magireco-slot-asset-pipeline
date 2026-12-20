import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_review_voice_dwell as audit


class DwellTest(unittest.TestCase):
    def row(self, ms, f, old=True):
        return dict(start_ms=str(ms), source_frame=str(f), first=str(f+100), shift="100", legacy=str(old))

    def test_float_drift_vs_ceiling(self):
        self.assertEqual(audit.rounding(self.row(13800, 415)), "LEGACY_FILTER")
        self.assertEqual(audit.rounding(self.row(13800, 414, False)), "NO_NEAR_PREVIOUS_EDGE")
        self.assertEqual(audit.rounding(self.row(16567, 498)), "MS_CEILING")

    def test_no_guessing_from_destination_only(self):
        row = self.row(16567, 498)
        row["shift"] = "0"
        with self.assertRaises(ValueError):
            audit.rounding(row)

    def test_signal_trailing_partial_excluded(self):
        wave = np.zeros((1441, 2))
        wave[480:960] = .05
        wave[-1] = 1
        self.assertEqual(audit.strong_tail(wave), (1, 2))
        self.assertEqual(audit.strong_tail(wave[-10:]), (0, 0))

    def test_clock_alias_is_not_native(self):
        with self.assertRaises(ValueError):
            audit.rounding(self.row(13800, 415, False))
