import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_pending_tail_energy as tail


class TailEnergy(unittest.TestCase):
    def test_coincident_and_independent_cuts(self):
        item = dict(bus="VOICE", timing="REVIEW_STOP_OR_CARRY", samples="4000", start_sample="0",
                    end_sample="4000", parent_frames=1, local_end_frame=1, past_primary=2400, past_own_cut=2400)
        self.assertEqual(tail.boundaries(item), {1600: ["primary", "own"]})
        self.assertEqual(tail.boundaries(dict(item, local_end_frame=2, past_own_cut=800)),
                         {1600: ["primary"], 3200: ["own"]})
        with self.assertRaisesRegex(ValueError, "wrong timing"):
            tail.boundaries(dict(item, bus="BGM"))

    def test_exact_zero_and_one_sample_do_not_share_a_category(self):
        data = np.zeros((500, 2), "<f4")
        self.assertEqual(tail.describe(data, 10, 0.)["signal"], "ZERO")
        data[-1, 0] = 1.
        part = tail.describe(data, 10, 1.)
        self.assertEqual(part["signal"], "NONZERO")
        self.assertEqual(part["tail_energy_fraction"], 1.)
        self.assertEqual(part["action"], "NO_AUTO_TRIM")

    def test_full_windows_are_local(self):
        data = np.ones((481, 2), "<f4")
        self.assertEqual(tail.describe(data, 1, 962.)["signal"], "WINDOW_GE_MINUS48")
        self.assertEqual(tail.describe(data, 2, 962.)["signal"], "NONZERO")

    def test_no_silent_overwrite_of_source_identity(self):
        with self.assertRaisesRegex(ValueError, "ambiguous sound"):
            tail.source_map({"a.ogg": "x", "b.ogg": "x"})
