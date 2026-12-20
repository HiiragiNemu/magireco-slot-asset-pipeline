import unittest

from tools.frida_runtime_probe import audit_native416_route_exits as audit


class RouteExitsTest(unittest.TestCase):
    def test_skipped_column_and_deferred_last(self):
        rows = [dict(group="8", row="2", selectors="[0, 2, 4]", path="a>b>d", deferred="d:DEFERRED")]
        x = audit.visits(rows, {"a": "x", "x": "b", "b": ""}, {"d"})
        self.assertEqual(["OTHER_ROW_SUCCESSOR", "DEFERRED_TARGET", "DEFERRED_ORIGIN"],
                         [z["relation"] for z in x])
        self.assertEqual((2, "b", "x"), (x[0]["next_col"], x[0]["next_populated"], x[0]["editorial"]))
        self.assertFalse(any(z["elapsed_known"] for z in x))
        for slots in ("[0,2]", "[0,2,2]", "[2,0,4]"):
            with self.assertRaises(ValueError):
                audit.visits([dict(rows[0], selectors=slots)], {"a": "b", "b": ""}, {"d"})

    def test_absence_is_not_an_explicit_lock(self):
        z = dict(control_present=False, lock_frame_raw=None, lock_frame=0,
                 lock_frame_source="fnRegist_default_when_control_object_missing")
        self.assertEqual("NO_CONTROL", audit.control(z, ""))
        with self.assertRaises(ValueError):
            audit.control(z, "0")
        with self.assertRaises(ValueError):
            audit.control(dict(z, lock_frame_raw=0), "")
        positive = dict(control_present=True, lock_frame_raw="80", lock_frame=80,
                        lock_frame_source="GBoss_control_element_parameter")
        self.assertEqual("CONTROL_80", audit.control(positive, "80"))
        with self.assertRaises(ValueError):
            audit.control(dict(positive, lock_frame=0), "80")

    def test_clock_advance_must_not_look_initial(self):
        n = dict(local_time=0, calculated_time=0, time_remap_pointer=None, advance_enabled=1, calc_enabled=1,
                 children=[])
        self.assertEqual(2, len(list(audit.nodes([dict(n, children=[n])]))))
        with self.assertRaises(ValueError):
            list(audit.nodes([dict(n, children=[dict(n, calculated_time=1)])]))


if __name__ == "__main__":
    unittest.main()
