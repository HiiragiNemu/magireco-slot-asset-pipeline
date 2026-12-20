import unittest

from tools.frida_runtime_probe import audit_native416_ranch_side_layers as side


class SecondaryTests(unittest.TestCase):
    def test_primary_and_edit_are_distinct(self):
        self.assertEqual(side.margins(90, 143, 158, 102197, 100672),
                         {"raw_room": 6603, "nonzero_room": 8128, "after_main": 15872})
        for past in [(90, 143, 150, 102197, 100672), (90, 88, 158, 102197, 100672),
                     (90, 143, 158, 102197, 102198)]:
            with self.assertRaises(ValueError):
                side.margins(*past)

    def test_first_pass_uses_parent_time(self):
        row = dict(first="85", end="145", source_frames="60", layout_frames="60",
                   identity="patch:1717", status="STRUCTURAL_KEY")
        end = dict(row, first="145", end="205", identity="patch:1718")
        side.continuous(85, 205, [row, end])
        for bad in [dict(end, first="144"), dict(end, first="60"), dict(end, identity="")]:
            with self.assertRaises(ValueError):
                side.continuous(85, 205, [row, bad])

    def test_equal_period_does_not_authorize_replacement(self):
        d = dict.fromkeys(("event", "host", "cut", "host_frames", "loop", "mode", "node_flags",
                           "child_order", "slot", "parameter_sha256"), "ok")
        unbound = dict(d, tag="0", host_first="232", local_first="0", local_end="90",
                       renderer_state="3", identity="", bound_same_span="normal")
        normal = dict(unbound, tag="1", renderer_state="1", identity="main:2505", name="normal")
        decl = dict(first="232", end="322", same_span="0x70000001:main:2505")
        self.assertEqual(side.same_span(unbound, normal, decl), (232, 322))
        for bad in [dict(normal, tag="0"), dict(normal, host_first="0"), dict(normal, identity="main:2506")]:
            with self.assertRaises(ValueError):
                side.same_span(unbound, bad, decl)
