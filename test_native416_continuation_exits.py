import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_continuation_exits as audit


class ContinuationExitTests(unittest.TestCase):
    def test_existing_phase(self):
        h = dict(host="M", start="0", frames="180", loop="136", flags="[0, 3, 1]")
        lp = dict(host="M", identity="main:2353", first=136, end=180, source_frames=44)
        x = audit.continuation(h, [lp], 187, 252)
        self.assertEqual([i for k, i in x], [*range(7, 44), *range(28)])
        with self.assertRaises(ValueError):
            audit.continuation(h, [lp, lp], 187, 252)
        with self.assertRaises(ValueError):
            audit.continuation(dict(h, loop="0"), [lp], 187, 252)

    def test_immediate_stop_precedes_next_voice(self):
        z = dict(operation="STOP_MASK", request="75", delay_ms="0", nominal_slots_1="8|9|10")
        self.assertEqual(audit.hazard(187, 402105, 4800, [z]),
                         dict(before_stop=102905, after_next_start=98105, extra_before_trigger=65,
                              actual_trigger_known=False))
        self.assertEqual(audit.hazard(252, 402105, 4800, [z])["extra_before_trigger"], 0)
        with self.assertRaises(ValueError):
            audit.hazard(187, 402105, 4800, [dict(z, nominal_slots_1="18")])

    def test_tail_half_open(self):
        w = np.zeros((1602, 2), np.float32)
        w[1599, :] = 1
        self.assertEqual(audit.compare_tail(w, 0, 1)["nonzero"], 0)
        w[1600, 0] = 1
        self.assertEqual(audit.compare_tail(w, 0, 1)["nonzero"], 1)
        self.assertAlmostEqual(audit.compare_tail(w, 0, 1)["energy"], 1/3)
        with self.assertRaises(ValueError):
            audit.compare_tail(w[:1600], 0, 1)
