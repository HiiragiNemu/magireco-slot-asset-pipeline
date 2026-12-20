import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac1101_picture_deltas as audit


class DeltaTest(unittest.TestCase):
    def setUp(self):
        self.body = dict(role="background", identity="b", first=0, end=2, source_frames=2,
                         slot=5, order=1, tag=1, default_draw="True", runs="[[0,2,0],[2,4,0]]")
        self.effect = dict(self.body, role="screen_overlay", identity="o", order=2, runs="[[0,2,0]]")

    def test_edit_holds_only_background(self):
        legacy = audit.spans([self.body, self.effect], 4, False)
        slots = audit.spans([self.body, self.effect], 4, True)
        self.assertEqual(legacy[2], (("b", 1), (), ()))
        self.assertEqual(slots[2], (("b", 0), (), ()))
        self.assertEqual(legacy[1][1], (("o", 1),))

    def test_no_extra_draw_or_fallback(self):
        for row in (dict(self.body, default_draw="False"), dict(self.body, runs="[[0,2,0]]"),
                    dict(self.body, source_frames=1)):
            with self.assertRaises(ValueError):
                audit.spans([row], 4, True)

    def test_reverse_tag_is_not_wall_time(self):
        layer = dict(self.body, identity="low", tag=2)
        atop, _, covered = audit.spans([self.body, layer], 2, True)[1]
        self.assertEqual(atop, ("b", 1))
        self.assertEqual(covered, (("low", 1),))

    def test_source_shift_can_be_invisible(self):
        b = np.array([[[[255, 0, 0]]], [[[0, 0, 0]]]], "u1")
        o = np.full((1, 1, 1, 3), 100, "u1")
        store = {"b": (b, None), "o": (o, np.full((1, 1, 1), 255, "u1"))}
        a, c = [audit.compare_layers((("b", i), (("o", 0),), ()), store) for i in range(2)]
        self.assertEqual(audit.compare(a[0], c[0]), (1, 255, 85.))
        self.assertEqual(audit.compare(a[1], c[1]), (0, 0, 0.))
