import unittest

from tools.frida_runtime_probe import audit_native416_category_queries as s


class TriggerTests(unittest.TestCase):
    def test_not_kind(self):
        for c in [119, 122, 142, True]:
            with self.assertRaises(ValueError):
                s.request(c, 1, 0)
        for n in [0, 27]:
            with self.assertRaises(ValueError):
                s.request(109, n, 2)

    def test_guide_and_base(self):
        for c in (13, 25, 30, 81):
            self.assertEqual(s.request(c, 1, 1, {"282", "2aa"}), 1)
        for c, expected in [(31, 8), (32, 2), (116, 2), (102, 0)]:
            self.assertEqual(s.request(c, 1, 0, {"2aa"}), expected)
            self.assertEqual(s.request(c, 1, 0, {"282", "2aa"}), 7)
            self.assertEqual(s.request(c, 1, 5, {"2aa"}), 5)

    def test_special_number_edges(self):
        for n in (1, 5, 6, 20, 21, 22, 26):
            expected = 7 if n <= 5 else 2 if n == 21 else 6
            self.assertEqual(s.request(109, n, 0, {"282", "2aa"}), expected)
            self.assertEqual(s.request(109, n, 6, {"2aa"}, True), 8 if n <= 20 else 5)
            self.assertEqual(s.request(109, n, 6, {"2aa"}), 8 if n <= 5 else 6)
        self.assertEqual(s.request(109, 20, 0, {"2aa"}), 7)
        self.assertEqual(s.request(109, 21, 4, {"2aa"}), 4)
        self.assertEqual(s.request(109, 22, 1, {"2aa"}), 2)

    def test_buttons(self):
        for b in s.BUTTONS:
            self.assertEqual(s.request(82, 180, 4, {b}), 7)
        self.assertEqual(s.request(82, 1, 4, {"2aa"}), 4)

    def test_same_id_is_not_same_slot(self):
        row = dict(family="ac4911", category=109, kind=122, dir_no=22, row=21)
        cells = s.evaluate(row, {2: "a", 7: "a"}, s.cases(109, 22))
        self.assertEqual([x["state"] for x in cells], ["BASE", "OTHER_PATH_REQUIRED"])
        self.assertFalse(cells[1]["exclude"])
