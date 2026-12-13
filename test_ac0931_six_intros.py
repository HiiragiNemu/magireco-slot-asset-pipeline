import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac0931_six_intros as audit


class SixIntros(unittest.TestCase):
    def test_empty_old_resolution_only_for_exact_missing_slot(self):
        row = dict(scene_name="ac0931_004", resolved_events="", resolved_source_count="0", row_index="3",
                   event_info_index="3083", code_hex="0x75546a257075634f", code_ascii_le="Ocup%jTu")
        self.assertTrue(audit.bound_route(row))
        for changed in [dict(scene_name="ac0931_005"), dict(code_ascii_le="OcupOyA#"),
                        dict(code_hex="0x01"), dict(row_index="4"), dict(event_info_index="3082")]:
            self.assertFalse(audit.bound_route(row | changed))

    def test_digital_silence_only(self):
        wave = np.zeros((12, 2), dtype="f4")
        wave[1, 1] = .1
        wave[6, 0] = -.5
        info = audit.zero_tail(wave, 2, 9, 11)
        self.assertEqual(info, dict(first_signal=3, last_signal=8, margin=0,
                                    samples_over_cut=5, zero_omitted=3))
        for i in (7, 10):
            bad = wave.copy()
            bad[i, 1] = 1e-25
            with self.assertRaises(ValueError):
                audit.zero_tail(bad, 2, 9, 11)

    def test_silence_nan_and_short_boundary(self):
        for sample in [np.zeros((6, 2)), np.full((6, 2), np.nan), np.ones(6), np.ones((6, 1))]:
            with self.assertRaises(ValueError):
                audit.zero_tail(sample, 0, 6, 6)
        with self.assertRaises(ValueError):
            audit.zero_tail(np.ones((2, 2)), 1, 5, 4)

    def test_full_length_is_not_599_or_legacy_extension(self):
        self.assertEqual(audit.N, 3780)
        self.assertEqual(audit.SAMPLES, 6048000)
        self.assertEqual((audit.FRAMES-audit.CUT)*6, 186)
