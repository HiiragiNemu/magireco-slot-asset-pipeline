import unittest

from tools.frida_runtime_probe import audit_native416_request_policy as policy


class RequestPolicyTests(unittest.TestCase):
    def test_selector_holes_are_not_blank_cuts(self):
        cells = [101, 0, 302] + [0]*6
        self.assertEqual([policy.sequence(cells, i) for i in range(9)], [101, 101]+[302]*7)
        self.assertIsNone(policy.sequence([0, 101]+[0]*7, 0))
        for slots, i in [([0], 0), (cells, 9), (cells, -1), (cells, False), ([-1]*9, 4)]:
            with self.assertRaises(ValueError):
                policy.sequence(slots, i)

    def test_same_cuts_different_requests(self):
        self.assertEqual(policy.handoff(0, ["play_B", "calc"]), "CALL_RESUME")
        self.assertEqual(policy.handoff(1, ["play_B", "calc"]), "NO_PREDECESSOR")
        self.assertEqual(len(set(policy.DEVICE)), 10)
        for mode in (2, None, True, "0"):
            with self.assertRaises(ValueError):
                policy.handoff(mode, ["play_B", "calc"])

    def test_blank_only_breaks_this_path_if_calculated(self):
        for ops in (["calc"], ["play_blank", "calc"]):
            self.assertEqual(policy.handoff(0, ops+["play_B", "calc"]), "NO_PREDECESSOR")
        self.assertEqual(policy.handoff(0, ["play_blank", "play_B", "calc"]), "CALL_RESUME")
        with self.assertRaises(ValueError):
            policy.handoff(0, ["play_B"])
        with self.assertRaises(ValueError):
            policy.handoff(0, ["guess", "calc"])

    def test_refuse_an_extra_scene_or_an_offset(self):
        event = dict(event="e", family="f", primary_index="0", code="0x123", secondary="", overlays="", control="")
        cut = dict(event="e", scene="e", cut="e", role="primary", cut_offset="0", cut_frames="260")
        instance = dict(cut_name="e", cut_start_frame=0, cut_end_frame=259, instance_offset_frames=0)
        scene = dict(name="e", cuts=[instance])
        snap = dict(arch="arm64", event_code="0x123", group_name="f", scene_count=1, scenes=[scene])
        policy.single_cut(event, cut, snap)
        for x, y, z in [(dict(event, control="other"), cut, snap), (event, dict(cut, cut_offset="1"), snap),
                        (event, cut, dict(snap, scene_count=2)), (event, cut, dict(snap, event_code="0x999"))]:
            with self.assertRaises(ValueError):
                policy.single_cut(x, y, z)
        instance["instance_offset_frames"] = 1
        with self.assertRaises(ValueError):
            policy.single_cut(event, cut, snap)
