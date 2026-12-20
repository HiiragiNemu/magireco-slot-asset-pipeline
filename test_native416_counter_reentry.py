import unittest

from tools.frida_runtime_probe import audit_native416_counter_reentry as audit


class ReentryTests(unittest.TestCase):
    def test_same_event_has_two_positions(self):
        hit = dict(col="6", event="count", next_col="7", next_event="count")
        row = {6: "count", 7: "count"}
        for asked, expected in [(0, "ABSENT"), (6, "FINAL_IF_CHANGED"), (7, "SAME_EVENT_REENTRY")]:
            self.assertEqual(audit.visit(hit, audit.reg.locks.initial(row, asked)), expected)
        hit.update(col="7", next_col="", next_event="")
        self.assertEqual(audit.visit(hit, audit.reg.locks.initial(row, 7)), "FINAL_IF_CHANGED")

    def test_replacement_does_not_skip_intermediate(self):
        hit = dict(col="6", event="count", next_col="8", next_event="end")
        row = {6: "count", 7: "side", 8: "end"}
        self.assertEqual(audit.visit(hit, audit.reg.locks.initial(row, 7)), "SCENE_ONLY_UNTOUCHED")
        self.assertEqual(audit.visit(hit, audit.reg.locks.initial(row, 8)), "OTHER_ROOT_REPLACES")
        with self.assertRaises(ValueError):
            audit.visit(dict(hit, next_event="wrong"), audit.reg.locks.initial(row, 8))

    def test_shared_tail_promotes_then_overrides(self):
        cases = audit.witnesses(0x43C78C0, 34, 3)
        self.assertEqual(cases[8], ["0>0:2aa", "1>1:2aa"])
        self.assertIn("0>0:282|2aa", cases[7])
        self.assertNotIn(8, audit.witnesses(0x43C7854, 102, 3))
        self.assertNotIn(7, audit.witnesses(0x43C7864, 147, 3))

    def test_109_needs_its_own_number(self):
        self.assertIn(8, audit.witnesses(0x43C7B08, 109, 20))
        self.assertNotIn(7, audit.witnesses(0x43C7B08, 109, 22))
        with self.assertRaises(ValueError):
            audit.witnesses(0x43C78C0, 109, 1)
        with self.assertRaises(ValueError):
            audit.witnesses(0, 1, 1)
