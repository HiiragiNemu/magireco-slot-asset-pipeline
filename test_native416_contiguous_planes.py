import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_contiguous_planes as audit


class ContiguousPlanesTests(unittest.TestCase):
    def test_partial_not_opaque(self):
        a = np.array([[0, 0], [1, 254], [0, 255], [255, 255]], np.uint8)
        self.assertEqual(audit.coverage(a), dict(opaque=1, blank=1, partial=2, first_visible=1,
                                                end_visible=4, max_coverage=2))
        self.assertIsNone(audit.coverage(a[:1])["end_visible"])
        with self.assertRaises(ValueError):
            audit.coverage(a.astype(float))

    def test_replay_not_new_content(self):
        a = dict(identity="a", first=0, end=2, local_first="0", local_end=2, replay="False", retrigger_audio="False")
        b = dict(a, first=2, end=3, local_end=1, replay="True")
        keys = {"a": ["x", "y"], "b": ["x", "y"]}
        self.assertEqual(audit.apply_spans([a, b], keys, 3, 1), (keys["a"], ["x", "y", "x"]))
        for change in (dict(identity="b"), dict(retrigger_audio="True"), dict(first=1), dict(local_first="1")):
            with self.assertRaises(ValueError):
                audit.apply_spans([a, dict(b, **change)], keys, 3, 1)

    def test_repeated_frame_counted_once_per_pair(self):
        p, c = audit.shared_pairs(dict(a=list("XXZ"), b=list("XXYZ"), c=["Z"]))
        self.assertEqual(len(p), 3)
        self.assertEqual(c, {("a", "b"): 2, ("b", "c"): 1, ("a", "c"): 1})
