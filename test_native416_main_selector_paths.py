import unittest

from tools.frida_runtime_probe import audit_native416_main_selector_paths as audit


class SelectorPathsTest(unittest.TestCase):
    def test_flag_path_retains_unflagged_input(self):
        for kind in (119, 122):
            for i in range(9):
                self.assertEqual(audit.requested(kind, i, latch=True, first=True, cce=True), i)
                self.assertEqual(audit.requested(kind, i, cs1=True, first=True), 2)
                self.assertEqual(audit.requested(kind, i, cs1=True, first=True, other=True),
                                 3 if kind == 122 else 2)

    def test_latch_and_priority(self):
        for kind in (119, 122):
            for cce, expected in ((True, 7), (False, 8)):
                self.assertEqual(audit.requested(kind, 6, cs1=True, latch=True, cce=cce, other=True), expected)
        self.assertEqual(audit.requested(38, 1, promote=True), 2)
        self.assertEqual(audit.requested(38, 4, promote=True), 4)
        self.assertEqual(audit.requested(115, 3, cs1=True, latch=True), 3)

    def test_backtrack_keeps_index(self):
        row = {1: "a", 6: "result", 7: "result"}
        self.assertEqual(audit.lookup(row, 0), (None, ""))
        self.assertEqual(audit.lookup(row, 8), (7, "result"))
        self.assertNotEqual(audit.lookup(row, 6), audit.lookup(row, 7))

    def test_invalid_states(self):
        for kind, i in ((0, 0), (121, 7), (119, 9), (122, -1), (119, True)):
            with self.assertRaises(ValueError):
                audit.requested(kind, i)
        with self.assertRaises(ValueError):
            audit.requested(38, 1, promote="0")

    def test_promoted_row_from_csv(self):
        z = dict(family="ac0913", kind="38", row="9", cells="4", assignments="0:p|2:a|4:b|7:c",
                 repeated_event="", repeated_columns="")
        p = audit.probe(z)
        self.assertEqual(p["row"], 9)
        self.assertTrue(p["changed_on_early_promotion"])
        self.assertEqual((p["effective_1"], p["effective_2"]), ("p", "a"))
