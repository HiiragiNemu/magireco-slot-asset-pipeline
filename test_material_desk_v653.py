import hashlib
from collections import Counter
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import quote

from tools.frida_runtime_probe import material_desk_v653 as d

s=d.s


class SeasonTests(TestCase):
    def test_calendar_and_color_sets(self):
        items=list(s.order())
        self.assertEqual(Counter(k for k,_,_ in items),{"M188":12,"M189":10,"M190":14,"M191":18,"M192":18,"M193":6})
        names=[z for _,_,lst in items for z in lst]
        self.assertEqual(len(names),240)
        self.assertEqual(len(set(names)),240)
        self.assertEqual(sum(r[1] for r in s.REELS.values()),21607)
        self.assertTrue(all("__" not in s.stem(k) for k in s.REELS))
        self.assertEqual([x[1] for x in items[:12]],list(s.MONTHS))

    def test_legacy_pointer(self):
        old=(quote(d.m.OUT.name+"/"+d.desk.here)+"\n").encode()*2
        with patch.object(s,"PREVIOUS",hashlib.sha256(old).hexdigest().upper()):
            new=d.switch(old,False)
            self.assertNotEqual(old,new)
            self.assertEqual(old,d.switch(new,True))
            with self.assertRaises(ValueError):
                d.switch(new,False)
            with self.assertRaises(ValueError):
                d.switch(old+b"changed",False)

    def test_nonzero_and_wrong_owner(self):
        name="ac3402_BB_nml_lev_close"
        shared=dict(owner="ac3402",name=name,source_sha256="hash",identity="i",frames="80")
        x=dict(shared,size="512x416",named_hosts=name,approved="False",render="False",events="",
               source_file="file",check="CHECK_OTHER_PARENT")
        card=dict(shared,path="file",size="512x416",disposition="CHECK_CONTEXT",panel="",pair="",owner_limit="",
                  target_cut="",cut_id="")
        raw=dict(shared,path="file",dims="512x416",audio="ZERO",pictures="79",serifu="no",hash_binding="MEASURED",
                 hosts=name,approved="False",event_credit="False",failure="",restriction="",status="CHECK_CONTEXT")
        s.guard(x,raw,card,set())
        for field,val in [("source_sha256","other"),("audio","NONZERO"),("audio","ABSENT"),("pictures","1"),
                          ("owner","ac6004"),("owner","ac7115"),("serifu","yes"),("dims","512x288")]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                s.guard(x,dict(raw,**{field:val}),card,set())
        with self.assertRaises(ValueError):
            s.guard(x,raw,card,{"ac3402"})

    @patch.object(s.v,"check")
    def test_alias_exactness(self,mock):
        common=dict(name="a",source_sha256="b",frames="10",size="40x416")
        x=dict(common,check="REFERENCE_ONLY",peer="id",assessment="IDENTICAL_MP4",source_file="file")
        raw=dict(common,canonical="id",frame_sequence="seq",path="file")
        card=dict(common,preview_target="id",relation="IDENTICAL_MP4",path="file")
        peer=dict(common,identity="id")
        s.alias(x,card,raw,peer,"seq")
        mock.assert_called_once()
        for bad in [dict(peer,source_sha256="z"),dict(peer,identity="d"),dict(peer,frames="11")]:
            with self.assertRaises(ValueError):
                s.alias(x,card,raw,bad,"seq")
        with self.assertRaises(ValueError):
            s.alias(x,card,raw,peer,"xx")
