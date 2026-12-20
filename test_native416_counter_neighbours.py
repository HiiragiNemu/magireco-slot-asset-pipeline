import unittest

from tools.frida_runtime_probe import audit_native416_counter_neighbours as audit


class NeighbourTests(unittest.TestCase):
    def test_explicit_does_not_equal_absent(self):
        empty = dict(leaves=[], callback="")
        trees = {"a": {0: {5: empty}}, "b": {1: {5: empty}, 0: {6: empty}}, "c": {0: {}}}
        steps = audit.timeline({8: "b", 6: "a", 7: "c"}, trees)
        self.assertEqual([(i, j) for i, _, j, _ in steps], [(6, 0), (7, 0), (8, 0), (8, 1)])
        z = audit.replacement(steps, 6, 5)
        self.assertEqual((z["relation"], z["next_col"], z["next_scene"]), ("EMPTY_ROOT", 8, 1))
        self.assertEqual(audit.replacement(steps, 6, 7)["relation"], "NO_LATER_DEFINITION")

    def test_same_id_is_a_distinct_selector(self):
        steps = audit.timeline({6: "a", 7: "a"}, {"a": {0: {5: dict(leaves=[dict(dynamic=True)], callback="")}}})
        self.assertEqual(audit.replacement(steps, 6, 5)["relation"], "COUNTER")
        self.assertEqual(audit.replacement(steps, 7, 5)["later_count"], 0)

    def test_full_membership_and_key(self):
        row = dict(base_name="a", row_index="7", selector_raw="8", scene_name="e",
                   route_status="ok", code_ascii_le="a1", event_info_index="77", kind="9", code_hex="0x1")
        events = {"e": dict(family="a", key="a1", info="77", kind="9", code="1", event="e", routes="7:8")}
        self.assertEqual(audit.by_route([row], events, {"e"}), {("a", 7): {8: "e"}})
        for data in ([row, row], [dict(row, code_hex="0x2")], [dict(row, selector_raw="7")]):
            with self.assertRaises(ValueError):
                audit.by_route(data, events, {"e"})

    def test_no_propagating_side_aliases(self):
        self.assertEqual(audit.options("ac0904_116", audit.SHARED, ""), {"duplicate_count": 1})
        with self.assertRaises(ValueError):
            audit.options("ac0904_116", "bad", "")
        with self.assertRaises(ValueError):
            audit.options("ac7201_001", "", "ac1102_1on_2on_set:0")
