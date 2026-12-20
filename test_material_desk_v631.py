import unittest

import numpy as np

from tools.frida_runtime_probe import material_desk_v631 as hub
from tools.frida_runtime_probe import material_plates_v631 as mat


class MaterialGate(unittest.TestCase):
    def test_one_file_ten_chapters(self):
        self.assertEqual(len(mat.CHAPTERS), len(mat.INCLUDED))
        self.assertEqual(len(mat.INCLUDED), 10)
        self.assertTrue(mat.INCLUDED.isdisjoint(mat.REFERENCES))
        self.assertEqual(len(mat.INCLUDED | mat.REFERENCES.keys()), 21)
        self.assertEqual(mat.CHAPTERS[-1][:2], (1352, "角色资料 · END"))
        self.assertNotIn("__", hub.FILE)
        self.assertEqual(hub.REL, "MATERIAL/"+hub.FILE)

    def test_rgb_match_is_not_identity(self):
        p = np.zeros((75,2,2),np.uint8)
        self.assertEqual(mat.variants(1765,p,p,True), ("EXACT_ALIAS",0))
        with self.assertRaisesRegex(ValueError,"unconfirmed"):
            mat.variants(1765,p,p,False)
        with self.assertRaisesRegex(ValueError,"different image"):
            mat.variants(1765,p,p+1,True)

    def test_loop_is_not_an_exact_alias(self):
        p = np.zeros((75,2,2),np.uint8)
        q = p.copy()
        q[3,0,0] = 1
        self.assertEqual(mat.variants(1778,q,p,False)[0],"STILL_HOLD_NOT_ALIAS")
        with self.assertRaises(ValueError):
            mat.variants(1778,q,p,True)
        q[5] = 200
        with self.assertRaisesRegex(ValueError,"motion"):
            mat.variants(1778,q,p,False)

    def test_end_layout(self):
        p = np.full((2,232,416),240,np.uint8)
        q = p.copy()
        p[:,100:134,180:190] = 210
        q[:,132:166,180:190] = 210
        self.assertEqual(mat.variants(1354,q,p,False),("END_VERTICAL_OFFSET_PX",32))
        with self.assertRaises(ValueError):
            mat.variants(1354,p,p,False)

    def test_wrong_owner_and_unbound_sound(self):
        x = dict(owner="ac8005",identity="patch:1777",events="",catalogue_id="",
                 material_state="OUTSIDE_PENDING_MATRIX",embedded="NOT_AUDITED",
                 story_credit="False",render_allowed="False",frames="75",name="ac8005_no_bg_cc",
                 alpha_sha256="alpha",visual_sha256="pixels",mp4_sha256="mp4",path="ac8005_no_bg_cc.mp4",
                 source_decision="NO_NAMED_EDGE_CHECK_DYNAMIC_OR_UNUSED")
        raw = dict(x, disposition=x["source_decision"], type3="[]",same_usm="[]",hosts="[]",
                   selected_event="",same_usm_selected="[]",recovered_parent="False")
        mat.gate(x,raw,set())
        for kw in [dict(owner="ac7107"), dict(events="ac8005_001"),dict(catalogue_id="U207"),
                   dict(story_credit="True"),dict(embedded="PRESENT")]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                mat.gate(dict(x,**kw),raw,set())
        with self.assertRaises(ValueError):
            mat.gate(x,raw,{"ac8005"})
        with self.assertRaises(ValueError):
            mat.gate(x,dict(raw,type3='["ac0102_001"]'),set())

    def test_no_local_audio_does_not_make_material(self):
        self.assertEqual(len(mat.EVENTS),5)
        self.assertEqual({e.split("_")[0] for e in mat.EVENTS},set(mat.REASON))
        self.assertFalse(any(name.startswith(tuple(mat.REASON)) for _,_,name in mat.CHAPTERS))
