import unittest

from tools.frida_runtime_probe import audit_ac1101_picture_clocks as audit


class CatClockTest(unittest.TestCase):
    def test_shorter_parent_and_delayed_clock(self):
        key = [2, 5, 2, 5, 2, 5, -1]
        self.assertEqual(audit.timeline(key, [0, 3, 1], 4, 1, 4), [None, None, 0, 1])
        self.assertEqual(audit.timeline(key, [0, 3, 1], 4, 1, 9), [None, None, 0, 1, 2, 3, 1, 2, 3])

    def test_no_assumption_on_loop_or_end(self):
        for flags, n in [([0, 1, 1], 0), ([0, 3, 0], 1), ([0, 3, 1], 0)]:
            with self.assertRaisesRegex(ValueError, "unsupported"):
                audit.timeline([0, 2, 0, 2, 0, 2, -1], flags, 3, n, 4)

    def test_split_hold_from_extension(self):
        row = dict(first=0, end=3, slot=1, order=1, tag=1, source_frames=3,
                   identity="film", role="background", runs="[[0,3,0],[3,5,1]]")
        ticks, c = audit.project("test", [row], 5, dict(first=2, end=10, keep_end=9, out=8, out_end=15))
        self.assertEqual((c["hold_old"], c["hold_draft"], c["hold_in_parent"], c["hold_after_parent"]),
                         (5, 4, 2, 2))
        self.assertEqual([x["local"] for x in ticks if x["different_in_draft"]], [3])
        self.assertEqual(ticks[5]["expected_ordinal"], "")
        self.assertEqual(ticks[7]["draft"], "")
        with self.assertRaisesRegex(ValueError, "hole"):
            audit.project("test", [dict(row, runs="[[0,3,0]]")], 5,
                          dict(first=2, end=10, keep_end=9, out=8, out_end=15))

    def test_add_must_stay_unbound(self):
        base = dict(event="x", host="h", first=0, end=15)
        row = dict(base, source="add", status="NO_TABLE_NAME")
        v = dict(row, default_no_primitive="True", peer_scope="SAME_SPAN", substitute="False",
                 runtime_remap="UNOBSERVED", identity="", same_span="1:a")
        peer = dict(base, element="1", status="STRUCTURAL_KEY", blend="0", identity="a")
        audit.slot_check(row, v, peer)
        for change in (dict(substitute="True"), dict(identity="a"), dict(runtime_remap="RESOLVED")):
            with self.assertRaisesRegex(ValueError, "unsafe"):
                audit.slot_check(row, dict(v, **change), peer)
