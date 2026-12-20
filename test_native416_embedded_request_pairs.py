import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_embedded_request_pairs as audit


class PairChecks(unittest.TestCase):
    def test_silent_command_retains_overlap_but_has_no_fit(self):
        x = audit.contrast(np.eye(2), np.zeros((3, 2)), -2)
        self.assertEqual((x["overlap"], x["both_nonzero"], x["best_lag"]), (1, 0, None))
        self.assertTrue(x["silent_request"])
        self.assertFalse(x["screen_hit"])
        with self.assertRaises(ValueError):
            audit.contrast(np.eye(2), np.zeros((0, 2)), 0)

    def test_layer_is_not_event_zero(self):
        layer = dict(event="e", status="STRUCTURAL_KEY", first="54", cut_offset="0")
        cue = dict(event="e", blocked="False", nominal="5136", projected="5600", bus="SE")
        self.assertEqual(audit.clocks(layer, cue), (-81264, -80800))
        for bad in [dict(bus="BGM"), dict(blocked="True"), dict(event="another"), dict(bus="VOICE")]:
            with self.assertRaises(ValueError):
                audit.clocks(layer, {**cue, **bad})

    def test_support_is_not_identity_or_retime_permission(self):
        wave = np.random.default_rng(1).normal(size=(3*audit.BLOCK, 2))
        ref = np.pad(-wave*.4, ((12, 0), (0, 0)))
        result = audit.contrast(ref, wave, 15)
        self.assertTrue(result["screen_hit"])
        self.assertEqual((result["supporting"], result["shift"]), (3, -3))
        self.assertFalse(result["same_pcm"] or result["mix_embedded"] or result["retime"])

    def test_local_peak_needs_three_full_windows_and_plausible_start(self):
        a = np.random.default_rng(2).normal(size=(3*audit.BLOCK, 2))
        self.assertFalse(audit.contrast(a, a, audit.SPF+1)["screen_hit"])
        self.assertFalse(audit.contrast(a[:-1], a, 0)["screen_hit"])
        self.assertTrue(audit.contrast(a, a, -audit.SPF)["screen_hit"])
