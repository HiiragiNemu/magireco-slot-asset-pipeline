import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac5101_transformations as t


class TransformationRoutes(unittest.TestCase):
    def test_loop_uses_motion_not_crossfade_or_hold(self):
        seq = t.clock(554, 524, 674)
        self.assertEqual(seq, list(range(554))+list(range(524, 554))*4)
        self.assertEqual(t.clock(981, 891, 981), list(range(981)))
        for args in [(120, 120, 150), (150, 0, 180), (554, 524, 553)]:
            with self.assertRaises(ValueError):
                t.clock(*args)

    def test_only_round_up_nonzero_tail(self):
        common = np.ones((500, 2), "<f4")
        x = np.zeros((6500, 2), "<f4")
        x[4800, 1] = 1e-12
        self.assertEqual(t.span(3, [common, x]), (4, 1))
        x[4800, 1] = 0
        x[4799, 1] = 1
        self.assertEqual(t.span(3, [common, x]), (3, 0))
        with self.assertRaises(ValueError):
            t.span(3, [common, x, common])

    def test_audio_cannot_be_picked_by_loudness(self):
        with self.assertRaises(ValueError):
            t.video([], {}, {}, "auto")

    def test_cross_product_preserves_result_context(self):
        rows, events = [], {}
        for i in range(45):
            row = {0: "intro"+str(i//5), 5: "result"+str(i%26)}
            if i < 20:
                row[2] = "change"+str(i//2)
            for key, name in row.items():
                targets = []
                if key == 2:
                    targets = [str(2*(i//2)+j)+":2" for j in (0, 1)]
                events[name] = dict(info=name, key=name, kind="141", code=name,
                                    routes="|".join(targets), control="", secondary="", overlays="")
                rows.append(dict(row_index=str(i), selector_raw=str(key), scene_name=name,
                                 event_info_index=name, code_ascii_le=name, code_hex=name,
                                 base_name="ac5101", kind="141", route_status="ok",
                                 resolved_events="", resolved_source_count="0"))
        # Two alias rows must share a common entry; use nine entry IDs for 45 events total.
        for x in rows:
            if x["selector_raw"] == "0" and int(x["row_index"]) < 20:
                x.update(dict.fromkeys(("scene_name", "event_info_index", "code_ascii_le", "code_hex"),
                                       "intro"+str(int(x["row_index"])//6)))
        roster = t.cells(rows[::-1], events)
        self.assertEqual(len(roster), 10)
        self.assertEqual(roster[0]["result_a"], "result0")
        self.assertEqual(roster[0]["result_b"], "result1")
        with self.assertRaises(ValueError):
            t.cells(rows[:-1], events)
        with self.assertRaises(ValueError):
            t.cells(rows+[rows[1]], events)
        events["change4"]["secondary"] = "unknown"
        with self.assertRaises(ValueError):
            t.cells(rows, events)
