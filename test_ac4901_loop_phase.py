import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac4901_loop_phase as m


class RestartTests(unittest.TestCase):
    def test_timing_families(self):
        self.assertEqual(m.split(45, 75), [(75, 105), (105, 120)])
        self.assertEqual(m.split(65, 125), [(125, 140)])
        self.assertEqual(m.split(30, 80), [(80, 130), (130, 142)])
        for a, b in ((46, 76), (0, 15), (65, 124)):
            with self.assertRaises(ValueError):
                m.split(a, b)

    def test_no_frame_leak_from_previous_segment(self):
        source = np.arange(30)
        legacy = np.concatenate([m.reload(source, size) for size in (30, 15)])
        self.assertEqual(legacy[27:34].tolist(), [26, 27, 28, 0, 0, 1, 2])
        self.assertEqual(legacy[-1], 13)
        with self.assertRaises(ValueError):
            m.reload(source, 31)
        with self.assertRaises(ValueError):
            m.reload(source, 1)

    def test_balancing_preserves_108_disjoint_selects(self):
        items = [f"between(n,{2*j},{2*j+1})" for j in range(108)]
        expression = m.balanced(items)
        self.assertEqual(expression.count("+"), 107)
        self.assertEqual(expression.replace("(", "").replace(")", ""),
                         "+".join(items).replace("(", "").replace(")", ""))
        depth = high = 0
        for c in expression:
            depth += (c == "(")-(c == ")")
            high = max(depth, high)
        self.assertEqual(depth, 0)
        self.assertLessEqual(high, 8)
        with self.assertRaises(ValueError):
            m.balanced([])

    def test_collision_rejected_before_decoding(self):
        q = dict(file_first=12, file_end=27, required_loop=15)
        with self.assertRaisesRegex(ValueError, "collision"):
            next(m.sections("not_a_file", [q, q]))
        with self.assertRaisesRegex(ValueError, "schedule"):
            next(m.sections("not_a_file", [q]))


if __name__ == "__main__":
    unittest.main()
