import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac6007_handoff_sound as audit


class TestHandoffSound(unittest.TestCase):
    def test_mask_is_not_a_substring_and_unknown_is_not_a_stop(self):
        def op(kind, targets, delay=0):
            return dict(operation=kind, nominal_slots_1=targets, delay_ms=delay, ref20="234", request="75")
        rows = [op("STOP_MASK", "8|9|10|22|23|24"), op("STOP_CHANNEL", "6", 20),
                op("OP4", "6"), op("PLAY", "6")]
        self.assertEqual(audit.entry_targets(6, rows), ("", "234"))
        self.assertEqual(audit.entry_targets(2, rows), ("", ""))
        self.assertEqual(audit.entry_targets(22, rows), ("75", ""))

    def test_route_boundaries_exclude_editorial_neighbors(self):
        rows = [dict(route=str(i), path=path, selectors="[0, 2]", exact_native_session="False")
                for i, path in enumerate(["A|B", "A|C"])]
        events = {e: dict(selector_visits=s) for e, s in
                  zip("ABC", ("174:0:0|174:1:0", "174:0:2", "174:1:2"))}
        self.assertEqual(audit.route_edges(events, rows), [("0", "A", "B"), ("1", "A", "C")])
        rows[1]["selectors"] = "[0, 4]"
        with self.assertRaisesRegex(ValueError, "selector"):
            audit.route_edges(events, rows)

    def test_parent_offset_cannot_be_dropped(self):
        key = dict(local_start_frame=1, event_global_start_frame=13)
        node = dict(event_id="A", z2d_node="cap.z2d", motion_keys=[key], cut_instance_offset_frames=12)
        event = dict(scenes=[dict(cuts=[dict(z2d_nodes=[node])])], presentation_frame_count=40)
        item = dict(event="A", z2d_name="cap", start_frame=13, start_ms=433,
                    timing_evidence="static_parent_gfd_z2d_event_global_start_plus_exact_child_callback_frame_0")
        self.assertEqual(audit.check_child(item, event), 20800)
        item.update(start_frame=1, start_ms=33)
        with self.assertRaisesRegex(ValueError, "child clock"):
            audit.check_child(item, event)
        node["motion_keys"].append(key)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            audit.check_child(item, event)

    def test_stop_candidate_vs_play_and_zero_tail(self):
        ops = {"B": [dict(operation="STOP_CHANNEL", nominal_slots_1="6", delay_ms=0, request="65"),
                     dict(operation="PLAY", nominal_slots_1="3", delay_ms=0, ref20="2193")]}
        items = [dict(event="A", slot=slot, request=q, local_sample=1600, wave=wave)
                 for slot, q, wave in [(6, 1034, np.ones((1700, 2))), (3, 2192, np.zeros((1601, 2)))]]
        a, b = audit.edge_rows([("0", "A", "B")], {"A": dict(parent_frames=2)}, ops, items)
        self.assertEqual((a["tail"], a["nonzero"], a["entry_stop"]), (100, 100, "65"))
        self.assertFalse(a["player_clock_observed"])
        self.assertEqual((b["tail"], b["nonzero"], b["entry_stop"], b["entry_play_same_slot"]),
                         (1, 0, "", "2193"))

    def test_partial_blocks_and_adjacent_calls(self):
        def voice(start, end):
            return dict(event="A", slot=8, request=1, bus="VOICE", start=start,
                        end=end, wave=np.ones((end-start, 2), "<f4"))
        a, b = voice(0, 1400), voice(400, 1800)
        a["wave"][400:880] = .00001
        pair = audit.overlap(a, b)
        self.assertEqual((pair["blocks"], pair["both_above"], pair["remainder"]), (2, 1, 40))
        self.assertIsNone(audit.overlap(a, voice(1400, 1530)))
        self.assertEqual(audit.overlap(a, voice(1399, 1440))["blocks"], 0)
