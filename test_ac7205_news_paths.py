import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac7205_news_paths as audit


class NewsPathTests(unittest.TestCase):
    def test_forward_is_not_adjacent(self):
        index = {"a": 0, "b": 1, "c": 2}
        self.assertEqual(audit.projection(["a", "c", "z"], index, "z"), (("a", "c"), True, False))
        self.assertEqual(audit.projection(["a", "b"], index, "z"), (("a", "b"), True, True))
        self.assertFalse(audit.projection(["b", "a"], index, "z")[1])
        self.assertFalse(audit.projection(["b", "b"], index, "z")[1])

    def test_cannot_silently_bridge_an_unknown_or_mixed_dimension_midpoint(self):
        for path in ([], ["z"], ["z", "a"], ["a", "z", "b"], ["a", "x", "b"]):
            with self.assertRaises(ValueError):
                audit.projection(path, {"a": 0, "b": 1}, "z")

    def test_only_opaque_in_both_phases_counts(self):
        rgb = np.zeros((2, 4, 3), "u1")
        rgb[1, :, 1] = [33, 32, 200, 200]
        a = np.array([[255, 255, 255, 0], [255, 255, 254, 255]], "u1")
        row, = audit.phase_difference(rgb, a, 1, 1)
        self.assertEqual([row["joint_opaque"], row["delta_gt32"], row["alpha_peak"]], [2, 1, 255])
        for shift, frames in [(0, 1), (-1, 1), (1, 2), (1, 0)]:
            with self.assertRaises(ValueError):
                audit.phase_difference(rgb, a, shift, frames)

    def test_no_guessing_a_single_resource_from_a_set(self):
        with self.assertRaises(ValueError):
            audit.resources(bytes(204))
        self.assertEqual([audit.SINGLES[k][0] for k in (audit.NULL, audit.BLUE, audit.RED)], [86, 88, 89])
