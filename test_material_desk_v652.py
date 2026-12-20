from unittest import TestCase
from unittest.mock import patch
import hashlib
from urllib.parse import quote

from tools.frida_runtime_probe import material_desk_v652 as d

m=d.m


class MaterialContract(TestCase):
    def setUp(self):
        src=dict(name="ac9902_024_UI_AT_ibu",owner="ac9902",identity="patch:1",frames="320",source_sha256="hash")
        self.r=dict(src,dims="384x312",path="file",audio="ABSENT",serifu="no",hash_binding="MEASURED",
                    pictures="10",event_credit="False",approved="False",failure="",restriction="",
                    hosts=src["name"],status="CHECK_CONTEXT")
        self.x=dict(src,size="384x312",source_file="file",events="",approved="False",render="False",
                    named_hosts=self.r["hosts"],check="CHECK_OTHER_PARENT")
        self.c=dict(src,path="file",size="384x312",owner_limit="",panel="",pair="",cut_id="",
                    disposition="CHECK_CONTEXT")

    def test_silent_gate(self):
        m.gate(self.r,self.c,self.x,set())
        for field,value in [("audio","NONZERO"),("audio","ZERO"),("pictures","1"),("serifu","yes"),
                            ("source_sha256","other"),("path","wrong"),("event_credit","True")]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                m.gate(dict(self.r,**{field:value}),self.c,self.x,set())

    def test_no_admission_from_event_or_ineligible_source(self):
        for x in [dict(self.x,events="ac9910_002"),dict(self.x,render="True"),dict(self.x,check="REFERENCE_ONLY")]:
            with self.assertRaises(ValueError):
                m.gate(self.r,self.c,x,set())
        for kind in ("ac6003","ac6004","ac6005","ac7101","ac7117","ac0931","ac5402"):
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                m.gate(dict(self.r,hosts=kind+"_bg"),self.c,dict(self.x,named_hosts=kind+"_bg"),{"ac5402"})

    def test_reference_not_reel(self):
        for item in [dict(self.c,cut_id="U191"),dict(self.c,panel="old"),dict(self.c,owner_limit="held")]:
            with self.assertRaises(ValueError):
                m.gate(self.r,item,self.x,set())
        self.assertEqual(m.panel_for(dict(self.x,owner="ac9050",name="ac9050_tx_count_uwa_09_lp",
                                          check="NO_DIRECT_EDGE"))[0],"unbound")

    def test_layout(self):
        old=[dict(name=f"prior{i}") for i in range(20)]
        old[11]["name"]="ac9902_025_UI_AT_ibu_middle"
        layout=list(m.layout(old))
        names=[n for _,_,lst in layout for n in lst]
        self.assertEqual((len(layout),len(names),len(set(names))),(95,124,124))
        self.assertEqual(names[11:13],["ac9902_024_UI_AT_ibu","ac9902_025_UI_AT_ibu_middle"])
        self.assertEqual(sum(r[1] for r in m.REELS.values()),20130)
        self.assertTrue(all("__" not in m.stem(g) for g in m.REELS))
        self.assertFalse(any("lv0_ef_waku_shot" in x for x in names))
        self.assertTrue(all(s.endswith("_LP") for s in names if s.startswith("ac9408")))

    def test_bookmark_roundtrip(self):
        previous=(quote(m.old.OUT.name+"/"+d.desk.here)+"\n").encode()*2
        with patch.object(m,"PREVIOUS",hashlib.sha256(previous).hexdigest().upper()):
            new=d.switch(previous,False)
            self.assertEqual(d.switch(new,True),previous)
            self.assertNotEqual(new,previous)
            for x in (new,b"other"+previous,previous+previous):
                with self.assertRaises(ValueError):
                    d.switch(x,False)

    def test_bad_packet_or_timestamp(self):
        part=dict(identity="id",start_frame=0,end_exclusive=1,frames=1,name="card")
        scan=dict(pts=[0],packets=[b"x"],images=[b"a"])
        for field in ("pts","packets","images"):
            with self.subTest(field=field),self.assertRaises(ValueError):
                m.v.verify_cuts(dict(scan,**{field:[123]}),[part],{"id":scan})
