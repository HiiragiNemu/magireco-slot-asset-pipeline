import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_paint_rocket_readback as replay


class ReviewLoopProof(unittest.TestCase):
    def test_signed_l1(self):
        basis = np.array([[0, 255], [255, 0]], dtype=np.uint8)
        m = replay.differences(basis, np.array([[253, 0]], np.uint8))
        self.assertEqual(m.tolist(), [[508, 2]])
        self.assertEqual(replay.evidence(m, [1], [0])[0]["next_best_margin"], 506)
        with self.assertRaises(ValueError):
            replay.differences(basis, basis.astype(np.int8))

    def test_reject_tie_or_wrong_reference(self):
        for scores, prior, trial in (([0, 0], 1, 0), ([1, 0], 0, 1), ([0, 1], 0, -1), ([0, 1], 2, 1)):
            with self.assertRaises(ValueError):
                replay.evidence(np.array([scores]), [prior], [trial])

    def test_no_missing_or_double_counted_phase(self):
        m = np.array([[5, 1, 2]])
        self.assertEqual(replay.evidence(m, [1], [1])[0]["requested_error"], 1)
        with self.assertRaises(ValueError):
            replay.evidence(m, [1, 1], [1])


if __name__ == "__main__":
    unittest.main()
