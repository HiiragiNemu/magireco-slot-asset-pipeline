import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.frida_runtime_probe import material_desk_v634 as d
from tools.frida_runtime_probe import material_native_shelf_v634 as w


def view(**fields):
    rec = dict(identity="main:1", owner="ac0902", dims="232x232", canonical="main:1",
               prior="", restriction="", audio="ABSENT", pictures="2", hash_binding="MEASURED",
               failure="", event_credit="False", approved="False", hosts="ac0902_001",
               name="ac0902_serifu_mom_cosA_sup2", status="CHECK_PORTRAIT_OR_FRAME",
               named_hits="1", frames="40", frame_sequence="abc")
    return dict(rec, **fields)


class NativeShelf(unittest.TestCase):
    def test_uniqueness_and_editorial_totals(self):
        self.assertEqual(list(w.META), [f"M{i}" for i in range(152, 162)])
        self.assertEqual(sum(row[2] for row in w.META.values()), 516)
        self.assertEqual(sum(row[3] for row in w.META.values()), 50405)
        self.assertEqual(len({w.stem(key) for key in w.META}), 10)
        for k in w.META:
            self.assertNotIn("__", w.stem(k))
            self.assertNotIn("512x288", w.META[k])
        self.assertEqual(len(w.CARD), 12)
        self.assertEqual(w.ROLES["kur"], "黑江")
        self.assertNotIn("kuro", w.ROLES)
        self.assertNotIn("kuro", w.TX)
        self.assertNotIn("黑", w.ROLES["kbn"])

    def test_material_strict(self):
        for sound in ("ABSENT", "ZERO"):
            w.gate(view(audio=sound), "M156", [], {})
        for kw in (dict(dims="240x232"), dict(audio="PRESENT_OR_EMPTY"), dict(approved="True"),
                   dict(prior="M010"), dict(event_credit="True"), dict(hosts="ac6004_002"),
                   dict(pictures="1"), dict(canonical="b"), dict(name="test_LP"), dict(failure="io"),
                   dict(named_hits="0"), dict(hash_binding="PRIOR_RECEIPT"), dict(owner="ac0909")):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                w.gate(view(**kw), "M156", [], {})
        with self.assertRaises(ValueError):
            w.gate(view(), "M156", ["ac6003"], {})

    def test_unplaced_comparison_never_claims_an_episode(self):
        single = view(name="ac0902_serifu_mom_cosA_sup1", status="NO_DIRECT_EDGE", named_hits="0", hosts="")
        w.gate(single, "M156", [], {})
        with self.assertRaises(ValueError):
            w.gate(single, "M156", ["ac0902"], {})
        with self.assertRaises(ValueError):
            w.gate(dict(single, name="unknown"), "M156", [], {})

    def test_alias_or_index_not_second_video(self):
        canonical = view()
        other = view(identity="main:2",status="MATCH_OTHER_PICTURE")
        self.assertEqual(w.alias_action(other, {"main:1":{"group":"M156"}}, {"main:1":canonical}, {}, {}),
                         ("SAME_PICTURE", "M156"))
        with self.assertRaises(ValueError):
            w.alias_action(dict(other,frames="41"), {}, {"main:1":canonical}, {}, {})
        for kwargs, expected in [({"name":"action_LP"}, "LOOP_INDEX"), ({"pictures":"1"}, "STATIC_PLATE"),
                                 ({"dims":"240x232"}, "WIDE_ORIGINAL")]:
            self.assertEqual(w.alias_action(view(**kwargs), {}, {}, {"main:1":[]}, {}), (expected,""))
        self.assertEqual(w.alias_action(view(), {}, {}, {"main:1":["ac6005"]}, {}), ("BLOCKED_CALLER",""))

    def test_all_bubble_stops_are_inside_the_source(self):
        parts = [dict(group="M158", frames=20, start_frame=20*i, name="q_tx_hanabi_iroha", heading="彩羽")
                 for i in range(108)]
        self.assertEqual(d.bubbles(parts)[-1], [2140,"彩羽 · 烟花"])
        self.assertLess(d.bubbles(parts)[-1][0]+16, 2160)
        with self.assertRaises(ValueError):
            d.bubbles(parts[:-1])
        parts[53]["start_frame"] += 1
        with self.assertRaises(ValueError):
            d.bubbles(parts)

    def test_reject_nested_stage_before_external_film_check(self):
        src = SimpleNamespace(root=Path("data"))
        with self.assertRaisesRegex(ValueError, "sibling"):
            d.verify(src.root/d.OUT.parent/"stage"/"candidate", src, {}, {})

    def test_missing_held_list_and_malformed_desk_stop_publication(self):
        with self.assertRaises(ValueError):
            d.validate([], [], [])
        with self.assertRaises(ValueError):
            d.inject("<html></html>", [], [], [])
