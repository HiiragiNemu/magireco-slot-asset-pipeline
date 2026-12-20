"""Small offline regression fixtures for the 416 cut audit and single-edition shelf."""
import unittest
from collections import Counter

import numpy as np

from tools.frida_runtime_probe import slot_cut_boundaries_v639 as q
from tools.frida_runtime_probe import material_desk_v640 as d

t=d.t


class CutBoundaryTests(unittest.TestCase):
    def test_mask_is_not_persistent(self):
        self.assertEqual(q.mask_slots("0xe00380","0"),[8,9,10,22,23,24])
        self.assertEqual(q.mask_slots("0x3fc","1"),[3,4,5,6,7,8,9,10,33])
        self.assertEqual(q.mask_slots("0","0x80000000"),[64])
        for bad in ("-1","0x100000000"):
            with self.assertRaises(ValueError):
                q.mask_slots("0",bad)

    def test_do_not_silence_slot_on_its_later_start(self):
        self.assertNotIn(3,q.mask_slots("0xe00380","0"))
        self.assertEqual(q.measure(np.ones(89262,bool),9600,36*1600)["nonzero"],41262)
        self.assertEqual(q.measure(np.ones(60747,bool),94400,89*1600)["nonzero"],12747)

    def test_boundary_one_frame_earlier(self):
        for start,count,edge,missing,slack in ((0,197486,124,686,914),(94400,60747,97,1547,53)):
            sig=np.ones(count,bool)
            self.assertEqual(q.frame_end(start+count),edge)
            self.assertEqual(q.measure(sig,start,(edge-1)*1600)["nonzero"],missing)
            self.assertEqual(q.measure(sig,start,edge*1600)["verdict"],"INSIDE")
            self.assertEqual(edge*1600-start-count,slack)
        self.assertEqual(q.frame_end(1600),1)

    def test_after_own_cut_not_after_parent(self):
        sig=np.ones(102197,bool)
        self.assertEqual(q.measure(sig,104000,95*1600)["outside"],54197)
        self.assertEqual(q.measure(sig,104000,440*1600)["verdict"],"INSIDE")
        not_started=q.measure(sig,104000,41*1600)
        self.assertGreater(not_started["past"],not_started["outside"])
        self.assertEqual(not_started["outside"],102197)

    def test_zero_difference_and_missing(self):
        a=np.array([True,False,False])
        self.assertEqual(q.measure(a,0,1)["verdict"],"ZERO_ONLY")
        self.assertEqual(q.measure(a,0,0)["verdict"],"SIGNAL")
        self.assertEqual(q.measure(np.zeros(30,bool),100,110)["last_signal_exclusive"],0)
        with self.assertRaises(ValueError):
            q.measure(a,-1,500)
        with self.assertRaises(ValueError):
            q.measure(a.astype(float),0,100)


class MaterialDeskTests(unittest.TestCase):
    def setUp(self):
        self.groups=t.chapters()
        self.flat=[name for group in self.groups.values() for _,names in group for name in names]

    def test_delta_not_triple_counted(self):
        self.assertEqual(len(self.flat),len(set(self.flat)))
        self.assertEqual(len(self.flat),339)
        self.assertEqual(sum(map(len,self.groups.values())),163)
        self.assertEqual(sum(x[3] for x in t.META.values()),34766)
        self.assertEqual((len(t.META),len(set(t.META)-{t.FIX})),(14,13))
        for key,(_,dims,num,*_) in t.META.items():
            self.assertEqual(sum(len(names) for _,names in self.groups[key]),num)
            self.assertNotIn(dims,("512x288","416x232"))
            self.assertNotRegex(t.stem(key),r"__(?:none|ja|zh)$")
        self.assertFalse(set(self.flat)&(set(t.SMALL)|t.MVS))

    def test_missing_intro_and_alias(self):
        self.assertEqual(self.groups["U173"],[("补回的入场",(t.SIDE,)),("旧版停留",(t.SIDE+"_LP",))])
        self.assertEqual([x for x in self.flat if "_impact_" in x],["ac7225_ibu_kakusei_junbi_obi_impact_L_add"])
        self.assertEqual(Counter(x[:6]for x in self.flat if "_tx_count_uwa_" in x),
                         dict(ac8050=24,ac8051=20,ac8052=24,ac8053=24))

    def test_menu_order_and_portraits(self):
        self.assertEqual([title for title,_ in self.groups["M163"]],list(t.LABELS))
        self.assertEqual([title for title,_ in self.groups["M166"]],list(t.LABELS))
        self.assertEqual(len({name.split(" · ")[0]for name,_ in self.groups["M162"]}),10)
        self.assertEqual(self.groups["M162"][1][1],("ac9061_L_001","ac9061_L_001_LP"))

    def test_fail_closed(self):
        x=dict(owner="ac3003",name="ac3003_music_kettei_01",dims="384x312",serifu="no",
               status="CHECK_CONTEXT",identity="x",canonical="x",prior="",restriction="",failure="",
               audio="ABSENT",hash_binding="MEASURED",pictures=10,event_credit="False",approved="False",
               named_hits=1,hosts="ac3003_selection")
        t.gate(x,"M164",[],set())
        for field,bad in (("canonical","alias"),("restriction","HOLD"),("audio","NONZERO"),("approved","True"),
                          ("hosts","ac6004_001"),("hosts","ac7117_scene"),("name","ac3003_mv_01"),
                          ("dims","512x288"),("owner","ac6003"),("status","NO_DIRECT_EDGE"),
                          ("pictures",1),("named_hits",0),("prior","U144"),("event_credit","True")):
            with self.subTest(field=field,bad=bad), self.assertRaises(ValueError):
                t.gate(dict(x,**{field:bad}),"M164",[],set())
        with self.assertRaises(ValueError):
            t.gate(x,"M164",["ac3003"],set())
        with self.assertRaises(ValueError):
            t.gate(x,"M164",[],{"ac3003"})

    def test_unknown_small_title_fails(self):
        with self.assertRaises(KeyError):
            d.small_title(dict(name="ac5505_at_dpl_01_garbage",owner="ac5505",dims="144x160"))

    def test_js_literal_escape(self):
        self.assertNotIn("</script>",d.u.encoded({"name":"</script>"}))


if __name__=="__main__":
    unittest.main()
