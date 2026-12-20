import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_boundary_samples as audit


class BoundarySampleTest(unittest.TestCase):
    def test_only_bound_single_sample(self):
        a = dict(unit="ac7206_001", request="10404", bus="SE", samples=20, destination_sample=0,
                 granule=21, policy="single_sub_minus80_sample_outside_editorial_boundary")
        b = dict(unit="ac7206_003", request="10406", bus="SE", start_sample=0, destination_sample=20)
        audit.bridge(a["unit"], a, b, 20, 40)
        for x, y in ((dict(a, granule=22), b), (a, dict(b, start_sample=2)), (a, dict(b, bus="VOICE")),
                     (dict(a, samples=19), b), (a, dict(b, request="10409"))):
            with self.assertRaises(ValueError):
                audit.bridge(a["unit"], x, y, 20, 40)

    def test_stereo_count_and_finite(self):
        a = np.zeros((3, 2), "<f4")
        b = a.copy()
        b[1] = [1e-7, 1e-8]
        self.assertEqual([1], audit.changed_indices(a, b).tolist())
        for wrong in (a[:-1], np.zeros(3), a+np.nan):
            with self.assertRaises(ValueError):
                audit.changed_indices(a, wrong)

    def test_sparse_packet_ranges(self):
        self.assertEqual([(2, 4), (6, 7), (10, 12)], audit.ranges([2, 3, 6, 10, 11]))
        self.assertEqual([], audit.ranges([]))
        with self.assertRaises(ValueError):
            audit.ranges([2, 2])


if __name__ == "__main__":
    unittest.main()
