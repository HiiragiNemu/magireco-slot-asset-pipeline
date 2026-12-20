import hashlib
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import quote

from tools.frida_runtime_probe import material_desk_v646 as desk

t = desk.t


class ForegroundMedia(TestCase):
    def setUp(self):
        self.row = dict(name="ac0905_SU3_ef_waku_S_3", dims="512x416", owner="ac0905", status="CHECK_CONTEXT",
                        audio="ABSENT", hash_binding="MEASURED", pictures="94", approved="False", event_credit="False",
                        serifu="no", canonical="x", identity="x", restriction="", failure="", frames="100",
                        source_sha256="hash", path="p", hosts="ac0905_SU3_ef_waku_S_3")
        self.status = dict(assessment="ALONGSIDE_416", exception="SCENE_OR_EFFECT_REVIEW", identity="x",
                           name=self.row["name"], source_sha256="hash", source_file="p")
        self.site = dict(event="ac0905_008", host=self.row["name"], held="False", coexists_416="True",
                         concurrent_frames="100", role="primary", past_cut="0", past_parent="0",
                         first="0", end="100", source=self.row["name"])

    def test_only_one_cut_per_identity(self):
        chapters = list(t.chapters())
        sources = [name for heading, items in chapters for name in items]
        self.assertEqual(len(chapters), 15)
        self.assertEqual(len(sources), 21)
        self.assertEqual(len(set(sources)), 21)
        self.assertIn(t.SINGLE, sources)
        self.assertNotIn("__none", t.STEM)

    def test_two_occurrences_ok_on_one_material(self):
        t.gate(self.row, self.status, [self.site, dict(self.site, event="ac0905_004")], set())

    def test_no_assumption_by_number(self):
        x = dict(self.row, name=t.SINGLE, hosts=t.SINGLE, frames="95")
        y = dict(self.status, name=t.SINGLE, assessment="SELF_NAME")
        t.gate(x, y, [], set())
        with self.assertRaises(ValueError):
            t.gate(x, y, [self.site], set())
        with self.assertRaises(ValueError):
            t.gate(self.row, self.status, [], set())

    def test_held_or_mixed_sources_are_not_silent_delivery(self):
        for col, value in [("audio", "PRESENT_OR_EMPTY"), ("owner", "ac6004"), ("owner", "ac7101"),
                           ("approved", "True"), ("canonical", "y"), ("dims", "512x288"),
                           ("source_sha256", "different"), ("hosts", "ac6005_010")]:
            with self.assertRaises(ValueError, msg=col):
                t.gate(dict(self.row, **{col: value}), self.status, [self.site], set())
        with self.assertRaises(ValueError):
            t.gate(self.row, dict(self.status, assessment="BOTH_CONTEXTS"), [self.site], set())
        with self.assertRaises(ValueError):
            t.gate(self.row, self.status, [self.site], {"ac0905"})

    def test_hold_applies_to_every_caller(self):
        for col, value in [("role", "secondary"), ("past_cut", "1"), ("held", "True"),
                           ("concurrent_frames", "0"), ("event", "ac7204_001"), ("end", "95")]:
            with self.assertRaises(ValueError, msg=col):
                t.gate(self.row, self.status, [self.site, dict(self.site, **{col: value})], set())


class Continuation(TestCase):
    def test_known_not_spoken_again(self):
        self.assertEqual(t.assess(dict(origin="EXACT", family="ac0914"), set()), "CHECK_05")
        self.assertEqual(t.assess(dict(origin="EXACT", family="ac1203"), set()), "KEEP_TEXT")
        for family in ("ac6003", "ac6004", "ac6005"):
            self.assertEqual(t.assess(dict(origin="EXACT", family=family), set()), "QUARANTINE")
        for family in ("ac7101", "ac7117", "ac0931"):
            self.assertEqual(t.assess(dict(origin="EXACT", family=family), set()), "EXCLUDED")
        self.assertEqual(t.assess(dict(origin="EXACT", family="ac1101"), {"ac1101"}), "HOLD")

    def test_extend_only_within_one_recording(self):
        self.assertEqual(t.extend(1050, 1097, 1103, True), 1103)
        self.assertEqual(t.extend(1050, 1097, 1103, False), 1097)
        self.assertEqual(t.extend(1050, 1097, None, False), 1097)
        self.assertEqual(t.extend(1050, 1097, 1097, True), 1097)

    def test_fail_on_unknown_gap_or_overlap(self):
        for args in [(0, 95, 102, True), (2, 1, None, False), (0, 95, None, True), (0, 95, 94, False)]:
            with self.assertRaises(ValueError):
                t.extend(*args)

    def test_subtitle_edge(self):
        p = [dict(first=1050, end=1103, zh="上一句", ja="甲"), dict(first=1103, end=1165, zh="下一句", ja="乙")]
        s = t.subtitle(p, "zh")
        self.assertEqual(s.count("00:00:36,767"), 2)
        self.assertIn("上一句", s)
        self.assertIn("下一句", s)
        self.assertNotIn("甲", s)
        with self.assertRaises(ValueError):
            t.subtitle(p, "none")

    def test_pointer_reversal_and_drift(self):
        old = quote(desk.prior.OUT.name+"/"+desk.here).encode()
        before = old+b" link "+old
        with patch.object(desk, "PREVIOUS", hashlib.sha256(before).hexdigest().upper()):
            after = desk.switch(before, False)
            self.assertNotEqual(before, after)
            self.assertEqual(desk.switch(after, True), before)
            with self.assertRaises(ValueError):
                desk.switch(before+b"changed", False)
            with self.assertRaises(ValueError):
                desk.switch(after, False)

    def test_page_anchor_conflict(self):
        for text in ("abc", "aa"):
            with self.assertRaises(ValueError):
                desk.replace(text, "z", "x")
        with self.assertRaises(ValueError):
            desk.replace("aa", "a", "x")
