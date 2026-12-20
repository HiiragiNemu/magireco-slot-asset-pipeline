import unittest

from tools.frida_runtime_probe import audit_native416_pending_contexts as audit


class ContextTest(unittest.TestCase):
    def setUp(self):
        self.items = {e: dict(voice="0", signature=e, projection="p") for e in "abc"}

    def test_holes_are_not_removable(self):
        a, b = [(1, "a"), (2, "b")], [(1, "a"), (4, "b")]
        self.assertNotEqual(audit.row_key(a, self.items), audit.row_key(b, self.items))
        self.assertEqual(audit.row_key(a, self.items, positional=False),
                         audit.row_key(b, self.items, positional=False))

    def test_body_differences(self):
        a, b = [(1, "a")], [(1, "b")]
        self.assertNotEqual(audit.row_key(a, self.items), audit.row_key(b, self.items))
        self.assertEqual(audit.row_key(a, self.items, "projection"), audit.row_key(b, self.items, "projection"))

    def test_repeat_is_not_a_blank(self):
        z = dict(family="f", row="0", assignments="6:a|7:a", distinct_events="1")
        rows, _ = audit.make_rows([(z, 1, [(6, "a"), (7, "a")])], self.items)
        self.assertEqual(rows[0]["repeated_columns"], "6|7")
        self.assertFalse(rows[0]["merge_allowed"])
        self.assertNotEqual(rows[0]["ordered"], audit.row_key([(6, "a")], self.items))

    def test_invalid_columns(self):
        for cells in ([], [(1, "a"), (1, "b")], [(2, "a"), (0, "b")], [(9, "a")], [(1, "z")]):
            with self.assertRaises(ValueError):
                audit.row_key(cells, self.items)
