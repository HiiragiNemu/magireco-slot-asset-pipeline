import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_delivery_branch_audio as audit


class DeliveryBoundaries(unittest.TestCase):
    def test_terminal_vs_adjacent_edit(self):
        rows = [dict(row="0", source_events="A|B"), dict(row="1", source_events="A|C")]
        self.assertEqual(audit.branch(rows, "B", "C"), ("0", "1"))
        with self.assertRaisesRegex(ValueError, "successor"):
            audit.branch(rows, "A", "B")
        with self.assertRaisesRegex(ValueError, "alternative"):
            audit.branch(rows, "B", "D")

    def test_duplicate_within_route(self):
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            audit.branch([dict(row="3", source_events="A|A")], "A", "B")

    def test_exclude_zero_suffix(self):
        x = np.ones((102197, 2), "<f4")
        x[100672:] = 0
        self.assertEqual(list(audit.regions(124800, x, 180800, 100672)),
                         [("INSIDE", 124800, 180800), ("OTHER_OUTCOME", 180800, 225472)])
        self.assertEqual(list(audit.regions(0, x, 100672, 100672)), [("INSIDE", 0, 100672)])
        for last in (0, 100671, 100673):
            with self.assertRaises(ValueError):
                list(audit.regions(0, x, 100672, last))

    def test_no_assignment_to_next_voice(self):
        wave = np.ones((10, 2), "<f4")
        with self.assertRaises(ValueError):
            list(audit.regions(10, wave, 10, 10))


if __name__ == "__main__":
    unittest.main()
