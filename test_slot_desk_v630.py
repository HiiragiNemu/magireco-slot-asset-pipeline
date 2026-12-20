import unittest

import numpy as np

from tools.frida_runtime_probe import slot_desk_v630 as desk
from tools.frida_runtime_probe import material_delta_v630 as mat
from tools.frida_runtime_probe import slot_shoot_review_v630 as shoot


class SilentMaterial(unittest.TestCase):
    def test_only_one_white_next_and_no_restart(self):
        names = [name for _, _, name, _ in mat.ORDER]
        self.assertEqual(len(set(names)), 5)
        self.assertEqual([name for name in names if "next" in name], ["ac1205_tx_next_30f"])
        self.assertEqual(sum(row[-1] for row in mat.ORDER), 326)
        self.assertFalse(mat.INCLUDED.intersection(mat.ALT | set(mat.WINDOWS)))
        self.assertNotIn("__", desk.MFILE)
        self.assertTrue(desk.MREL.startswith("MATERIAL/"))

    def test_shift_is_measured_but_not_merged(self):
        pixels = np.zeros((8, 232, 416), np.uint8)
        pixels[3:, 183:213, 274:389] = 128
        a, b = mat.measure(pixels), mat.measure(np.roll(pixels, 1, axis=2))
        self.assertEqual(a["first_lit"], 3)
        self.assertEqual(a["right"]+1, b["right"])
        self.assertEqual(a["bright_area"], b["bright_area"])

    def test_blank_not_mistaken_for_white_title(self):
        with self.assertRaisesRegex(ValueError, "nothing visible"):
            mat.measure(np.zeros((1, 232, 416), np.uint8))


class PhotoReview(unittest.TestCase):
    def setUp(self):
        self.rows = {"ac0910_008": dict(first=1144, se="781")}
        self.voice = dict(event="ac0910_008", bus="VOICE", slot="8", clock="parent_frame",
                          request="3184", local_first=36800, local_end=158391, first_sample=1867200,
                          end_sample=1988791, plays_in_plan=1)

    def test_full_line(self):
        a,b = shoot.cue(self.voice, self.rows)
        self.assertEqual(a, 1167*1600)
        self.assertEqual((b+1599)//1600, 1243)
        self.assertEqual(b-a, 121591)

    def test_child_local_or_global_drift_is_blocked(self):
        for kw in [dict(clock="child_frame"), dict(first_sample=1867201), dict(local_first=0),
                   dict(end_sample=1988790), dict(plays_in_plan=2), dict(slot="3"), dict(bus="BGM")]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                shoot.cue(dict(self.voice, **kw), self.rows)

    def test_wrong_se_or_missing_request_is_blocked(self):
        se = dict(self.voice, request="781", bus="SE", clock="event_ms", slot="3", local_first=0,
                  first_sample=1830400)
        self.assertEqual(shoot.cue(se, self.rows)[0], 1830400)
        with self.assertRaisesRegex(ValueError, "unbound SE"):
            shoot.cue(dict(se, request="780"), self.rows)
        with self.assertRaisesRegex(ValueError, "expected request"):
            shoot.mix({"AUDIO":[self.voice], "SHOTS":[]})

    def test_groups_and_coverage(self):
        self.assertEqual(set(shoot.PATHS), {"zh", "ja", "none"})
        self.assertEqual(shoot.SAMPLES, 2068800)
        self.assertEqual(shoot.TOTAL, 430+6*119+149)
        self.assertTrue(all(path.count("/") == 2 for path in shoot.PATHS.values()))

    def test_missing_opaque_frames_and_repeat_block(self):
        shots, parts, planes, bounds = [], [], {}, {}
        cur = 0
        for i, size in enumerate([430, 119, 119, 119, 119, 119, 119, 149]):
            extra = {0:65,7:4}.get(i,0)
            shots.append(dict(event=i, first=cur, end=cur+size, beyond_cut=extra, session_claim=False))
            for j, n in enumerate((size-80,80)):
                k = i*2+j
                parts.append(dict(event=i, identity=k, name=str(k), start_frame=cur, end_exclusive=cur+n,
                                  frames=n, digest=str(k)))
                planes[k] = dict(group="EDL_ONLY", name=str(k), frames=str(n), opaque=str(n),
                                 alpha_min="255", same_pair="", same_colour="")
                bounds[k] = dict(event=i, first=cur, end=cur+n, auto_remove="False", beyond_first=j*extra)
                cur += n
        shoot.validate_shots(shots, parts, planes, bounds)
        for kw in (dict(opaque="79"),dict(same_pair="x"),dict(alpha_min="254")):
            with self.assertRaisesRegex(ValueError, "opacity/overlap"):
                shoot.validate_shots(shots, parts, {**planes,15:dict(planes[15], **kw)}, bounds)
        parts[-1]["digest"] = parts[0]["digest"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            shoot.validate_shots(shots, parts, planes, bounds)


class ReviewDesk(unittest.TestCase):
    def setUp(self):
        self.holds = [dict(family=f"ac{9000+i}", status="HOLD" if i<11 else "QUARANTINED") for i in range(16)]
        self.groups, self.rows = [], []
        for i in range(122):
            k = f"M{i}" if i<113 else "S01" if i==113 else str(i)
            links = {lang:k+lang for lang in (("material",) if i<113 else ("zh","ja","none"))}
            kind = "material" if i<113 else "story"
            self.groups.append(dict(key=k, family="ac0910", links=links, kind=kind))
            for lang, url in links.items():
                self.rows.append(dict(group=k, family="ac0910", edition=lang, url=url,
                                      sha256=url, category=kind, technical_qa="PASS",
                                      auto_upload="False", human_record=desk.REVIEW))

    def test_no_promotion_or_duplicate(self):
        desk.validate_catalog(self.groups, self.rows, self.holds)
        for field, value in (("sha256",self.rows[1]["sha256"]), ("auto_upload","True"),
                             ("technical_qa","PENDING"),("edition","ja")):
            with self.assertRaises(ValueError):
                desk.validate_catalog(self.groups, [dict(self.rows[0], **{field:value})]+self.rows[1:], self.holds)
        self.rows[113]["human_record"] = "approved"
        with self.assertRaisesRegex(ValueError,"unreviewed"):
            desk.validate_catalog(self.groups, self.rows, self.holds)

    def test_forbidden_family_in_combined_name(self):
        for name in ["ac9001", "ac9015", "ac6003", "ac6004", "ac6005", "ac0931", "ac7107", "ac7117"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.rows[0]["family"] = self.groups[0]["family"] = "ac0910+"+name
                desk.validate_catalog(self.groups, self.rows, self.holds)
