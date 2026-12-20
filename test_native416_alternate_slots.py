import unittest

from tools.frida_runtime_probe import audit_native416_alternate_slots as audit


class SelectorPaths(unittest.TestCase):
    def test_priority_and_fallback(self):
        self.assertEqual([audit.task(x, 3, True) for x in (668, 664, 656, 640, 512, 0)], [1, 2, 6, 7, 8, 0])
        self.assertEqual(audit.task(16, 4), 3)
        self.assertEqual(audit.task(128), 6)
        with self.assertRaises(ValueError):
            audit.task(-1)

    def test_default_and_override_order(self):
        self.assertEqual([audit.base(i) for i in range(9)], [5, 6, 0, 1, 2, 3, 4, 5, 5])
        self.assertEqual(audit.base(0, True), 6)
        self.assertEqual(audit.base(1, lower=True), 5)
        self.assertEqual(audit.base(1, lower=True, opt_out=True), 6)
        self.assertEqual(audit.base(1, lower=True, keep=(4, 5, 6, 2)), 2)
        self.assertEqual(audit.base(1, lower=True, keep=(5, 5, 9, 2)), 5)
        self.assertEqual(audit.base(1, keep=(5, 0, 9, 7)), 7)
        with self.assertRaises(ValueError):
            audit.base(1, keep=(0, 0, 9, 10))

    def test_same_code_different_cells(self):
        a, b = audit.split({1: "A", 2: "B", 4: "C", 5: "D", 6: "E", 7: "E"}, 119)
        self.assertEqual((a[6], b[6], a[7], b[7]), ([6], [], [], [7, 8]))
        self.assertNotIn(0, a)

    def test_holes_fall_back_but_never_fill_missing_content(self):
        a, b = audit.split({0: "A", 2: "B", 5: "C", 7: "B"}, 122)
        self.assertEqual((b[2], a[5], b[5], b[7]), ([2, 3], [5, 6], [], [7, 8]))
        with self.assertRaises(ValueError):
            audit.split({9: "A"}, 119)
