from pathlib import Path
import tempfile
import unittest
import numpy as np

from tools.frida_runtime_probe import slot_caption_review_v618 as captions
from tools.frida_runtime_probe import material_native_v619 as materials
from tools.frida_runtime_probe import material_shared_v621 as shared
from tools.frida_runtime_probe import material_coverage_v623 as coverage
from tools.frida_runtime_probe import slot_caption_tail_v622 as tails
from tools.frida_runtime_probe import slot_evidence_ledger_v620 as ledger


class Captions(unittest.TestCase):
    def test_exact_programme(self):
        self.assertEqual(len(captions.SCOPE), 8)
        self.assertEqual(sum(x[1] for x in captions.SCOPE.values()), 157)
        self.assertEqual(sum(x[2] for x in captions.SCOPE.values()), 37)
        captions.check_family(38, "ac5001_ac5101", dict(ac5001="MAIN_REVIEW", ac5101="MAIN_REVIEW"))
        for bad in ["ac0931", "ac7103", "ac6003", "ac5001", "ac5101_ac5001"]:
            with self.assertRaises(ValueError):
                captions.check_family(38, bad, {})
        with self.assertRaises(ValueError):
            captions.check_family(38, "ac5001_ac5101", dict(ac5001="MAIN_REVIEW", ac5101="HOLD"))

    def test_name_and_tracks(self):
        z = {"filename": "双人__zh.mp4"}
        self.assertEqual(captions.locations({"zh": z, "kind": "story"})["ja"], Path("JP/story/双人__ja.mp4"))
        for x in ("../a__zh.mp4", "C:a__zh.mp4", "a.mp4", "a\n__zh.mp4"):
            with self.assertRaises(ValueError):
                captions.name_of({"filename": x}, "ja")

    def test_no_dropped_caption_or_shift(self):
        a = [[0, 3, "a"], [4, 9, "b"], [5, 11, "c"], [11, 12, "d"]]
        self.assertEqual(captions.check_track(8, a, a, a, 12), [])
        for bad in [a[:-1], a+a, [[-1, 3, "a"]]+a[1:], [[1, 3, "a"]]+a[1:], [[0, 3, " "]]+a[1:]]:
            with self.assertRaises(ValueError):
                captions.check_track(8, a, a, bad, 12)
        with self.assertRaises(ValueError):
            captions.check_track(8, a, a, a, 11)

    def test_text_only_patches_are_not_timing_fixes(self):
        a = [[i, i+1, "before"] for i in range(14)]
        b = [[i, i+1, "after" if i < 7 else "before"] for i in range(14)]
        self.assertEqual(captions.check_track(7, a, b, a, 14), list(range(1,8)))
        b[0][1] = 2
        with self.assertRaisesRegex(ValueError, "text-only"):
            captions.check_track(7, a, b, b, 14)

    def test_retime_not_reword(self):
        a = [[i, i+1, "原句"] for i in range(12)]
        b = [[0, 2, "原句"]]+a[1:]
        self.assertEqual(captions.check_track(4, a, b, b, 12), [1])
        b[0][2] = "改词"
        with self.assertRaisesRegex(ValueError, "text change"):
            captions.check_track(4, a, b, b, 12)

    def test_playlist_scope(self):
        programmes = [dict(files={k:str(i)+k for k in captions.EDITIONS}, changed_ja_pages=spec[2])
                      for i,spec in captions.SCOPE.items()]
        self.assertEqual([len(x)-1 for x in captions.playlists(dict(programmes=programmes)).values()], [5,8,8,8])
        programmes.append(programmes[0])
        with self.assertRaises(ValueError):
            captions.playlists(dict(programmes=programmes))

    def test_duplicate_reference(self):
        for entries in [[], [dict(seq="01")]*2]:
            with self.assertRaises(ValueError):
                captions.one(entries, seq="01")


class Material(unittest.TestCase):
    def test_proven_scope_and_uniqueness(self):
        self.assertEqual(sum(x[0] for x in materials.GROUPS.values()), 375)
        for f, (n, title, description) in materials.GROUPS.items():
            keys = materials.order_keys(f)
            self.assertEqual(len(keys), n)
            self.assertEqual(len(set(keys)), n)
            self.assertTrue(title and description)
            self.assertNotIn("__", materials.mkname(f))
        self.assertEqual(materials.mkname("ac0505").split("_")[0], "M120")
        self.assertEqual(materials.mkname("ac9022").split("_")[0], "M141")

    def test_unplaced_and_audio_not_included(self):
        for tag in ("1on_c006_yachiyo_M", "1on_c007_yachiyo_L", "3on_c008_yachiyo_hat"):
            self.assertNotIn(tag, materials.order_keys("ac0505"))
            self.assertIn(tag+"_LP", materials.order_keys("ac0505"))
        self.assertNotIn("cz1_hane_S_wht", materials.order_keys("ac2102"))
        self.assertNotIn("hat_shutter_lev", materials.order_keys("ac0928"))
        self.assertNotIn("1on_light_S_rbw", materials.order_keys("ac0503"))
        self.assertIn("1on_light_L_rbw", materials.order_keys("ac0503"))

    def test_release_gate(self):
        for f in ledger.BANNED | {"ac1102", "ac7118"}:
            with self.assertRaises(ValueError):
                materials.release_gate(f, "AUDIENCE_CODE_AUDIT")
        materials.release_gate("ac0505", "AUDIENCE_CODE_AUDIT")
        for state in ("QUARANTINED", "HOLD", "MAIN_REVIEW"):
            with self.assertRaises(ValueError):
                materials.release_gate("ac0505", state)

    @staticmethod
    def cases():
        clips = [dict(identity=f"p:{i}", frames=5, owner="ac0505", audio="absent") for i in range(4)]
        scans = {item["identity"]: dict(frame_sequence=seq,payload_sequence=str(i),source_audio="absent")
                 for i,(item,seq) in enumerate(zip(clips,"abbc",strict=True))}
        return clips, scans

    def test_old_and_new_duplicates(self):
        clips, scans = self.cases()
        old = [dict(dims="416x232/yuv420p", frames="5", frame_sequence="a", id="U073", first="9")]
        totals = materials.matched(clips, scans, old)
        self.assertEqual(totals, {"ac0505":10})
        self.assertEqual([x["alias"] for x in clips], ["prior","","current",""])
        self.assertEqual([x["start_frame"] for x in clips], [9,0,0,5])
        self.assertEqual(clips[2]["canonical"], "p:1")

    def test_different_dimensions_and_frames_not_equal(self):
        for size,n in [("512x288/yuv420p","5"),("416x232/yuv420p","6")]:
            clips, scans = self.cases()
            old = [dict(dims=size, frames=n, frame_sequence="a", id="U073", first="9")]
            self.assertEqual(materials.matched(clips, scans, old), {"ac0505":15})

    def test_no_sound_loss(self):
        clips, scans = self.cases()
        for val in ("nonzero", "unknown", "zero"):
            scans["p:0"]["source_audio"] = val
            with self.assertRaises(ValueError):
                materials.matched(clips, scans, [])


class Ledger(unittest.TestCase):
    def test_placements_not_timeline(self):
        event = {"ev":dict(family="ac", selectors="1:4|1:2")}
        selector = dict(family="ac", row="1", timeline_known="False", render_allowed="False",
                        assignments="2:ev|4:ev", cells="2", distinct_events="1")
        self.assertEqual(ledger.selector_links([selector], event), 2)
        for change in (dict(assignments="2:ev|2:ev"), dict(assignments="2:ev|0:ev"), dict(cells="1"),
                       dict(assignments="2:ev|4:other"), dict(timeline_known="True"), dict(render_allowed="True"),
                       dict(distinct_events="2"), dict(family="other")):
            with self.assertRaises(ValueError):
                ledger.selector_links([dict(selector, **change)], event)
        with self.assertRaises(ValueError):
            ledger.selector_links([selector,selector],event)

    def test_reference_not_admission(self):
        for f in ledger.QUARANTINE | {"ac0931", "ac7111", "ac1102"}:
            source = dict(owner=f, disposition="OTHER")
            self.assertEqual(ledger.safety(source, {"batch":"old13"}, {"ac1102"}), "REFERENCE_ONLY")
            self.assertEqual(ledger.safety(source, None, {"ac1102"}), "BLOCKED_OR_EXCLUDED")
            with self.assertRaises(ValueError):
                ledger.safety(source, {"batch":"v619"}, {"ac1102"})

    def test_table_keys_and_path_policy(self):
        with self.assertRaises(ValueError):
            materials.index([{"k":1}]*2, "k")
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            for path in ("MATERIAL/file__none.mp4", "MATERIAL/file__ja.mp4", "../bad.mp4",
                         "MATERIAL/dir/file.mp4", "C:/bad.mp4", "ZH/story/a.mp4", "MATERIAL/txt.md"):
                with self.assertRaises(ValueError):
                    ledger.safe_path(base, 619, path)
            self.assertEqual(ledger.safe_path(base,619,"MATERIAL/好.mp4").name,"好.mp4")

    def test_guide_safe_data(self):
        malicious = "</script><blink>INJECT</blink>"
        page = ledger.review_page([{"title":malicious}])
        self.assertNotIn(malicious, page)
        self.assertNotIn("__GROUPS__", page)
        self.assertNotIn("__COPY__", page)
        self.assertNotIn("__MOVIE__", page)

    def test_distinct_queues(self):
        for f in ("ac7118", "ac4001"):
            self.assertEqual(ledger.classify(f, "MAIN_REVIEW", {}, {}, {})[0], "MATERIAL_ONLY")
        self.assertEqual(ledger.classify("ac0931","MAIN_REVIEW",{},{},{})[0],"NO_PRODUCTION_TV")
        self.assertEqual(ledger.classify("f","MAIN_REVIEW",{},{"f":1},{})[0],"NONE_ORIGIN_CHECK")
        with self.assertRaises(ValueError):
            ledger.classify("f","MAIN_REVIEW",{},{},{})


class SharedEffects(unittest.TestCase):
    def test_shared_flashes_appear_once(self):
        order = shared.sequence()
        names = [name for group in order.values() for name in group]
        self.assertEqual(len(names), 80)
        self.assertEqual(len(set(names)), len(names))
        self.assertEqual(order["M143"][-2:], ["EF_shine_back_add", "EF_shine_housya_add"])
        self.assertEqual([len(x) for x in order.values()], [47, 27, 6])
        self.assertNotIn("ac0903_SU3_jaku_nom_LP", names)
        self.assertNotIn("ac0904_turuno_3on_c15", names)
        self.assertIn("ac0904_tsuruno_3on_wipe_add", names)

    def test_alpha_variants_retained_even_when_picture_is_aliased(self):
        clips = [dict(identity="a", product="M143", alias="", frames=10, alpha_sha256="X"),
                 dict(identity="b", product="M143", alias="current", canonical="a", frames=10, alpha_sha256="Y"),
                 dict(identity="c", product="M143", alias="", frames=7, alpha_sha256="Z")]
        self.assertEqual(shared.group_by_product(clips), {"M143":17})
        self.assertTrue(clips[1]["distinct_alpha"])
        self.assertEqual([x["start_frame"] for x in clips], [0,0,10])
        clips[1]["canonical"] = "missing"
        with self.assertRaises(ValueError):
            shared.group_by_product(clips)

    def test_empty_held_family_not_a_media_link(self):
        families = [dict(family="ac6004",disposition="QUARANTINED"), dict(family="ac0903",disposition="AUDIT")]
        groups = [dict(key="M143", kind="material",family="ac0903")]
        blocked = [{"family":"ac6004"}]
        self.assertEqual([x["material_groups"] for x in shared.update_families(groups,families,blocked)], ["","M143"])
        self.assertNotIn("material_groups", families[0])
        with self.assertRaisesRegex(ValueError,"blocked material"):
            shared.update_families(groups+[dict(key="bad",kind="material",family="ac6004")], families,blocked)

    def test_current_review_page_uses_exact_counts(self):
        page = ledger.review_page([], total=107, added=25, copy="local.txt")
        for token in ("__NEW__", "__TOTAL__", "__GROUPS__", "__COPY__", "__MOVIE__"):
            self.assertNotIn(token, page)
        for label in ("全部素材 107", "新增素材 25", 'href="local.txt"'):
            self.assertIn(label, page)


class TailTests(unittest.TestCase):
    def test_lead_gap_and_end(self):
        windows = list(tails.complement(10, 90, [(11,21), (39,80)]))
        self.assertEqual(windows, [("LEAD",10,11),("GAP",21,39),("TAIL",80,100)])
        self.assertEqual(list(tails.complement(10, 90, [(0,40), (40,111)])), [])

    def test_pages_need_own_voice(self):
        for ranges in ([], [(1,10)], [(100,110)], [(20,20)], [(20,50),(49,90)]):
            with self.assertRaises(ValueError):
                list(tails.complement(10,90,ranges))

    def test_subwindow_not_discarded(self):
        x = np.zeros((481,2))
        x[480] = (1,-1)
        m = tails.strength(x)
        self.assertEqual((m["active"],m["strong"],m["remainder"],m["remainder_db"]), (0,0,1,0))
        m = tails.strength(x[-1:])
        self.assertEqual((m["blocks"],m["remainder"]), (0,1))

    def test_activity_is_not_intelligibility(self):
        x = np.zeros((960,2))
        x[:480,:] = 0.01
        x[480:,:] = 0.1
        m = tails.strength(x)
        self.assertEqual((m["active"],m["strong"],m["remainder_db"]), (2,1,None))
        for a in (x[:0], x[:,0], x*np.nan):
            with self.assertRaisesRegex(ValueError, "bad samples"):
                tails.strength(a)


class Coverage(unittest.TestCase):
    def test_voice_overrides_se_for_context_only(self):
        events = {
            "a":dict(sources="x|y",voice="0",se="2",bgm_excluded="1",condition="CLOCK"),
            "b":dict(sources="y",voice="1",se="0",bgm_excluded="0",condition="PLANNED"),
            "c":dict(sources="z",voice="0",se="0",bgm_excluded="0",condition="HOST_COUNT")}
        contexts = [coverage.context(dict(identity=i,events=e),events)
                    for i,e in (("x","a"),("y","a|b"),("z","c"))]
        self.assertEqual([x["context"] for x in contexts],
                         ["HAS_SE_CONTEXT","HAS_VOICE_CONTEXT","NO_LOCAL_VOICE_OR_SE"])
        self.assertEqual(contexts[1]["plan_sites"],1)
        with self.assertRaises(ValueError):
            coverage.context(dict(identity="x",events="b"),events)

    def test_equal_export_not_replacement_source(self):
        a = dict(frames="11",sequence="h",identity="x",alpha_sha256="a")
        b = dict(a,identity="y",alpha_sha256="b")
        c = dict(a,identity="z",frames="12")
        result = coverage.identify([a,b,c],{("11","h"):"U111"})
        self.assertEqual(len(result),2)
        self.assertFalse(b["same_alpha_as_first"])
        self.assertTrue(b["other_source"])
        self.assertEqual(b["prior_catalogue"],"U111")
        self.assertFalse(c["prior_catalogue"])
        self.assertFalse(any(x["render_allowed"] or x["automatic_merge"] for x in [a,b,c]))


if __name__ == "__main__":
    unittest.main()
