import struct
import unittest

from tools.frida_runtime_probe import audit_native416_controller_categories as cat


class CategoryTests(unittest.TestCase):
    def test_bounds_and_wrong_input(self):
        jump = struct.pack("<119H", *range(119))
        self.assertEqual(cat.dispatch(jump, 23), 0x43C7854)
        self.assertEqual(cat.dispatch(jump, 141), 0x43C7854+4*118)
        self.assertEqual(cat.dispatch(jump, 142), 0x43C7864)
        self.assertNotEqual(cat.dispatch(jump, 82), cat.dispatch(jump, 142))
        for value in (True, -1, 65536):
            with self.assertRaises(ValueError):
                cat.dispatch(jump, value)

    def test_pattern_off_by_one_and_category_confusion(self):
        data = (179, 142, 180, 9, 0)
        cat.validate_pattern(data, "ac5102_P180", "ac5102", 142, 180, 179)
        for label, kind in [("ac5102_P179", 142), ("ac5102_P180", 82)]:
            with self.assertRaises(ValueError):
                cat.validate_pattern(data, label, "ac5102", kind, 180, 179)

    def test_visit_and_exact_family(self):
        events = [dict(family="ac5102", status="HOLD", event="x", event_key="key", event_info="1",
                       selector_visits="142:0:1")]
        groups = cat.group_index([dict(family="ac5102", group="99")], {"ac5102": "FIRST_WATCH"})
        cells = {(142, 0, 1): dict(scene_name="x", code_ascii_le="key", event_info_index="1")}
        main = [dict(kind=142, category=82, different_target=True)]
        row, = cat.assess(events, groups, main, cells)
        self.assertEqual((row["group_v483"], row["category"], row["video_error_proven"]), ("99", 82, False))
        self.assertEqual(cat.assess(events, groups, [], cells)[0]["comparison"], "NOT_MAIN_TABLE")
        events[0]["event_key"] = "bad"
        with self.assertRaises(ValueError):
            cat.assess(events, groups, main, cells)

    def test_multiple_families_per_group_and_withdrawal(self):
        labels = [dict(group="4", family="a"), dict(group="04", family="b")]
        scope = {"a": "FIRST_WATCH", "b": "FIRST_WATCH_DETAIL", "c": "HOLD"}
        self.assertEqual(cat.group_index(labels + labels, scope), {"a": "04", "b": "04"})
        for f in ("a", "c"):
            with self.assertRaises(ValueError):
                cat.group_index(labels + [dict(family=f, group="5")], scope)
