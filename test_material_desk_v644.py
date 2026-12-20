"""Offline release guards for event bounds and the secondary-display material lane."""
import unittest
from unittest.mock import patch
from hashlib import sha256
from urllib.parse import quote

from tools.frida_runtime_probe import slot_plate_event_bounds_v643 as logic
from tools.frida_runtime_probe import material_desk_v644 as desk


class ClockWindows(unittest.TestCase):
    def test_secondary_offset_is_already_applied(self):
        actual = logic.bounds(68, 116, 20, 96, 485)
        self.assertEqual(actual, dict(local_first=48, local_end=96, cut_end=116, past_cut=0, past_parent=0))
        self.assertEqual(logic.bounds(58, 106, 10, 96, 122)["past_cut"], 0)

    def test_actual_overrun(self):
        for limit in (250, 267):
            actual = logic.bounds(202, 292, 0, limit, limit)
            self.assertEqual(actual["past_parent"], 292-limit)
            self.assertEqual(actual["past_cut"], 292-limit)
        self.assertEqual(logic.bounds(240, 260, 80, 180, 195)["past_parent"], 20)

    def test_overlap_not_linear(self):
        self.assertEqual(logic.spans([(0, 141), (0, 75), (75, 195)], 195), (0, 141))
        self.assertEqual(logic.spans([(0, 45), (44, 104), (104, 358), (358, 608)], 608), (0, 1))
        self.assertEqual(logic.spans([(0, 16)] * 4, 16), (0, 16))

    def test_gap_is_not_an_authorization(self):
        self.assertEqual(logic.spans([(0, 59), (59, 164), (164, 238)], 267), (29, 0))
        self.assertEqual(logic.spans([], 80), (80, 0))
        self.assertEqual(logic.spans([(4, 19), (30, 55)], 20), (5, 0))

    def test_bad_windows(self):
        for a, end, offset in ((1, 2, 3), (0, 0, 0), (1, 2, -1), (-1, 1, 0)):
            with self.assertRaises(ValueError):
                logic.bounds(a, end, offset, 90, 90)
        with self.assertRaises(ValueError):
            logic.spans([(2, 1)], 3)


class DisplayLane(unittest.TestCase):
    def setUp(self):
        self.item = dict(owner="ac1204", name="ac1204_sub_EF_fade", dims="192x320", status="CHECK_CONTEXT",
                         identity="x", canonical="x", audio="ABSENT", prior="", restriction="", hash_binding="MEASURED",
                         approved="False", event_credit="False", serifu="no", failure="", named_hits="1",
                         hosts="ac1204_sub_EF_fade", pictures="1", frames="15", source_sha256="hash")
        self.site = dict(family="ac1204", name=self.item["name"], host=self.item["hosts"], size="192x320",
                         source_sha256="hash", caller_held="False", source_frames="15", layout="15",
                         role="primary", calls="0", past_cut="0", past_parent="0")

    def test_short_dark_is_material_not_standalone(self):
        desk.t.gate(self.item, "M176", [self.site], set())
        with self.assertRaises(ValueError):
            desk.t.gate(dict(self.item, name="ac1204_013"), "M176", [], set())

    def test_reject_held_or_different_sources(self):
        for key, value in (("role", "secondary"), ("size", "512x288"), ("source_sha256", "h2"),
                           ("caller_held", "True"), ("layout", "14"), ("calls", "1"), ("past_parent", "1")):
            with self.assertRaises(ValueError):
                desk.t.gate(self.item, "M176", [dict(self.site, **{key: value})], set())
        with self.assertRaises(ValueError):
            desk.t.gate(self.item, "M176", [], {"ac1204"})

    def test_require_named_silent_binding(self):
        for key, value in (("identity", "y"), ("audio", "PRESENT_OR_EMPTY"), ("dims", "416x232"),
                           ("status", "LOW_PRIORITY_512"), ("named_hits", "0"), ("restriction", "TV_OR_STORY"),
                           ("approved", "True"), ("event_credit", "True"), ("prior", "M145")):
            with self.assertRaises(ValueError):
                desk.t.gate(dict(self.item, **{key: value}), "M176", [], set())

    def test_each_once(self):
        groups = desk.t.order()
        self.assertEqual({k:len(items) for k, items in groups.items()}, {"M175":22, "M176":15})
        all_names = [name for group in groups.values() for _, items in group for name in items]
        self.assertEqual(len(all_names), len(set(all_names)))
        self.assertEqual(len(all_names), 64)
        self.assertNotIn("ac1204_sub_taiki_017", all_names)
        self.assertNotIn("ac1204_sub_taiki_013", all_names)
        self.assertFalse(any("__" in desk.t.stem(k) for k in groups))

    def test_rollback_requires_expected_pointer(self):
        src = quote(desk.old.OUT.name+"/"+desk.old.d.HERE).encode()
        before = b"a " + src + b" b " + src
        with patch.object(desk, "PREVIOUS", sha256(before).hexdigest().upper()):
            after = desk.switch(before, False)
            self.assertNotEqual(before, after)
            self.assertEqual(desk.switch(after, True), before)
            for stale in (before+b"x", src, after):
                with self.assertRaises(ValueError):
                    desk.switch(stale, False)
            with self.assertRaises(ValueError):
                desk.switch(after+b"change", True)


if __name__ == "__main__":
    unittest.main()
