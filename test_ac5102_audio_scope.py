import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac5102_audio_scope as a


class AudioScopeTests(unittest.TestCase):
    def test_exact_silence_weak_tails_and_partial_windows_remain_distinct(self):
        loud = np.ones((481, 2), dtype="<f4") * .3
        quiet = np.zeros_like(loud)
        self.assertEqual(a.compare(loud, quiet)["screen"], "AT_LEAST_ONE_ZERO")
        quiet[480, 1] = .00001
        self.assertEqual(a.compare(loud, quiet)["screen"], "AT_LEAST_ONE_BELOW_FLOOR")
        quiet[480, 1] = .25
        screen = a.compare(loud, quiet)
        self.assertEqual(screen["screen"], "OTHER_NONZERO")
        self.assertEqual(screen["shared_ge_minus80_samples"], 1)
        self.assertEqual(screen["shared_ge_minus48_10ms"], 0)
        self.assertEqual(a.compare(loud[:20], quiet[-20:])["shared_ge_minus80_samples"], 1)
        quiet[:, 1] = .03
        self.assertEqual(a.compare(loud, quiet)["screen"], "BOTH_IN_10MS_WINDOW")

    def test_opposite_channels_or_interleaving_are_not_algebraic_silence(self):
        v = np.zeros((480, 2))
        v[::2] = [.2, -.2]
        r = a.compare(v, v[::-1])
        self.assertEqual((r["shared_ge_minus48_10ms"], r["shared_ge_minus80_samples"]), (1, 0))
        self.assertFalse(r["both_pcm_equal"])
        with self.assertRaises(ValueError):
            a.compare(v, v[1:])
        with self.assertRaises(ValueError):
            a.metrics(v[:0])
        v[0] = np.nan
        with self.assertRaises(ValueError):
            a.metrics(v)

    def test_tail_alignment_uses_parent_not_length_of_whole_stem(self):
        signal = np.zeros((1700, 2))
        signal[-1] = [.25, -.25]
        site = dict(request="r", bus="VOICE", start_sample="1600", end_sample="3300", past_primary="100")
        result, = a.tail_report({"e": dict(frames=2, column=4)}, {"e": [site]}, {"r": signal}, {"r": {"slot": 8}})
        self.assertEqual((result["tail_samples"], result["last_above_floor"], result["tail_energy_fraction"]),
                         (100, 99, 1.0))
        with self.assertRaises(ValueError):
            a.tail_report({"e": dict(frames=2)}, {"e": [dict(site, end_sample="3200")]}, {"r": signal}, {})

    def test_slot_three_not_stopped_by_73_and_no_assumed_transition(self):
        controls = {k: dict(request=k, raw_w0="none", raw_w1="1", nominal_slots_1=slots)
                    for k, slots in (("72", "3|4"), ("73", "4"))}
        rows = [dict(row=i, col_4="action", col_7=z) for i, z in enumerate(("72", "73", ""))]
        a72, a73 = a.stop_context(rows, controls, [dict(event="action", slot=3, request="1559")])
        self.assertEqual(a72["tail_requests_in_mask"], "1559")
        self.assertEqual(a73["tail_requests_outside_mask"], "1559")
        self.assertIn("NOT_A_PROVEN_TRANSITION", a73["interpretation"])

    def test_intra_slot_effects_covered_without_miscounting_cross_slot_music(self):
        entries = [dict(bus="SE", request=k, start_sample=0, end_sample=960) for k in "abc"]
        waves = {k: np.ones((960, 2)) for k in "abc"}
        refs = {k: dict(slot=3 if k != "c" else 4) for k in "abc"}
        result, = a.overlaps({"e": entries}, waves, refs, {("e", "a"): 2, ("e", "b"): 1}, [])
        self.assertEqual((result["a_order"], result["b_order"]), (2, 1))
        self.assertTrue(result["same_slot"] and result["same_start"] and result["both_pcm_equal"])
        self.assertFalse(result["dispatch_proven"])
