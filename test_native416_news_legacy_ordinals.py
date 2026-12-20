import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_native416_news_legacy_ordinals as audit


class NewsOrdinals(unittest.TestCase):
    def test_stripes_above_255(self):
        data = np.zeros((2, 3, 16, 16), dtype="u1")
        data[:, 1, :, :8] = 15
        data[:, 2, :, :8] = 17
        data[1, 2, :, 8:] = 2
        bg, fg = audit.unpack(data.tobytes(), 2)
        self.assertEqual(bg.tolist(), [14, 14])
        self.assertEqual(fg.tolist(), [16, 528])
        data[0, 0, 2, 3] = 1
        with self.assertRaises(ValueError):
            audit.unpack(data.tobytes(), 2)

    @patch.object(audit, "encode", side_effect=lambda raw: raw)
    def test_dont_choose_archive_if_encoding_disagrees(self, _):
        exact = np.arange(10).reshape(5, 2)
        target = exact.copy()
        target[-1] = target[-2]
        winner, trials = audit.select_trial(target, exact, exact, True, audit.sha(exact))
        self.assertEqual(winner["trial"], "PAD_PREVIOUS")
        self.assertEqual([z["changed"] for z in trials], [1, 0])
        with self.assertRaises(ValueError):
            audit.select_trial(target, target, target, True, audit.sha(target))
        with self.assertRaises(ValueError):
            audit.select_trial(exact+1, exact, exact, True, audit.sha(exact))

    def test_separate_background_and_border(self):
        seq = np.arange(5)
        old = seq, np.array([0, 1, 2, 2, 4])
        bg, border = audit.project(old, (seq, seq), 5, 5, "PAD_PREVIOUS")
        self.assertEqual(bg.tolist(), [0, 1, 2, 3, 3])
        self.assertEqual(border.tolist(), [0, 1, 2, 2, 2])
        self.assertEqual(old[1][-1], 4)
        with self.assertRaises(ValueError):
            audit.project(old, old, 5, 5, "PAD_PREVIOUS")

    def test_unrelated_phase_change_rejected(self):
        seq = np.arange(10)
        with self.assertRaises(ValueError):
            audit.project((seq, np.zeros(10)), (seq, seq), 10, 10, "CFR_LAST")


if __name__ == "__main__":
    unittest.main()
