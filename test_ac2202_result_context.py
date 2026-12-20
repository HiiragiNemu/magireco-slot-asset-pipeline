import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac2202_result_context as audit


class ResultTest(unittest.TestCase):
    def test_partial_identity_does_not_authorize_merge(self):
        waves = {i: np.ones((512, 2), dtype="f") for i in [1, 2]}
        packets = {1: [b"a", b"b", b"c"], 2: [b"a", b"b", b"c"]}
        match = audit.compare(1, 2, packets, waves)
        self.assertTrue(match["exact"])
        self.assertFalse(match["merge_allowed"])
        waves[2][:256] = 0.
        with self.assertRaises(ValueError):
            audit.compare(1, 2, packets, waves)
        packets[2][0] = b"x"
        mismatch = audit.compare(1, 2, packets, waves)
        self.assertEqual((256, False), (mismatch["common_tail"], mismatch["merge_allowed"]))
        packets[2][2] = b"y"
        with self.assertRaises(ValueError):
            audit.compare(1, 2, packets, waves)
