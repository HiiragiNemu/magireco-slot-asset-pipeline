import hashlib
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import quote

from tools.frida_runtime_probe import material_desk_v649 as sut

m = sut.m


class PortraitContract(TestCase):
    def setUp(self):
        self.row = dict(name="ac5406_CC_chara_sub_kuroe", dims=m.SIZE, owner="ac5406", status="CHECK_CONTEXT",
                        audio="ABSENT", hash_binding="MEASURED", pictures="97", approved="False", event_credit="False",
                        serifu="no", canonical="x", identity="x", restriction="", failure="", frames="120",
                        source_sha256="hash", path="p", hosts="ac5406_CC_chara_sub_kuroe", extra=m.EXTRA)
        self.pending = dict(check="CHECK_OTHER_PARENT", assessment="SELF_NAME", owner="ac5406", identity="x",
                            name=self.row["name"], source_sha256="hash", source_file="p", size=m.SIZE,
                            approved="False", render="False", named_hosts=self.row["hosts"], events="")

    def test_group_order_unique_cuts_no_language_aliases(self):
        layout = list(m.layout())
        self.assertEqual(Counter(x[0] for x in layout), {"M178":7,"M179":4,"M116":4,"U197":8,"M180":3})
        sources = [name for _,_,cuts in layout for name in cuts]
        self.assertEqual(len(sources), 40)
        self.assertEqual(len(set(sources)), 40)
        self.assertEqual(sum(r[1] for r in m.REELS.values()), 4965)
        self.assertEqual(len({m.stem(g) for g in m.REELS}), 5)
        for group, label, cuts in layout:
            self.assertNotIn("__", m.stem(group))
            if group in {"M178","M179"}:
                self.assertEqual(cuts, (cuts[0], cuts[0]+"_LP"))
        self.assertEqual([x[1] for x in layout if x[0]=="M179"], ["环彩羽","七海八千代","黑江","暴走彩羽"])

    def test_source_has_to_be_measured_silent_and_bound(self):
        m.gate(self.row, self.pending, set())
        for field,value in (("canonical","other"), ("extra","wrong"), ("source_sha256","x"),
                            ("audio","PRESENT"), ("hash_binding","STALE"), ("dims","320x192"),
                            ("approved","True"), ("event_credit","True"), ("serifu","yes"), ("pictures","1")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                m.gate(dict(self.row, **{field:value}), self.pending, set())

    def test_reject_held_family_or_parent(self):
        for family in ("ac6003","ac6004","ac6005","ac7101","ac7117","ac0931","ac5402"):
            with self.subTest(family=family), self.assertRaises(ValueError):
                m.gate(dict(self.row, owner=family), dict(self.pending, owner=family), {"ac5402"})
            with self.subTest(host=family), self.assertRaises(ValueError):
                m.gate(dict(self.row, hosts=family+"_intro"), dict(self.pending, named_hosts=family+"_intro"), {"ac5402"})

    def test_no_implicit_event_or_unresolved_alternative(self):
        for change in (dict(events="ac5406_002"),dict(render="True"),dict(check="REFERENCE_ONLY"),dict(source_file="q")):
            with self.assertRaises(ValueError):
                m.gate(self.row,dict(self.pending, **change),set())
        names = self.row["name"]+"|ac5406_op"
        with self.assertRaises(ValueError):
            m.gate(dict(self.row,hosts=names),dict(self.pending,named_hosts=names),set())

    @patch.object(m,"decode",return_value=[b"a",b"b",b"c"])
    def test_old_slices_survive_as_an_exact_partition(self,_):
        a = dict(identity="a", name="first", prior_group="U173", group="M179", prior_first="0",
                 frames=2, start_frame=360, end_exclusive=362, sequence="ab")
        b = dict(a, identity="b", name="last", prior_first="2", frames=1, start_frame=362, end_exclusive=363)
        scans = {"a":{"images":[b"a",b"b"]},"b":{"images":[b"c"]}}
        result = m.compare_old("old",3,[b,a],scans)
        self.assertEqual([x["first"] for x in result],[360,362])
        for bad in ([a], [b], [a,dict(b, prior_first="1")]):
            with self.assertRaises(ValueError):
                m.compare_old("old",3,bad,scans)
        scans["b"]["images"]=[b"z"]
        with self.assertRaises(ValueError):
            m.compare_old("old",3,[a,b],scans)

    def test_reversible_bookmark_rejects_foreign_edits(self):
        before = quote(sut.desk.OUT.name+"/"+sut.desk.here).encode()*2
        with patch.object(m,"PREVIOUS",hashlib.sha256(before).hexdigest().upper()):
            after = sut.switch(before,False)
            self.assertNotEqual(before,after)
            self.assertEqual(sut.switch(after,True),before)
            for raw,restore in ((before,True),(after,False),(before+b"x",False),(b"x"+after,True)):
                with self.assertRaises(ValueError):
                    sut.switch(raw,restore)

    def test_listen_only_tracks_merge_by_digest_not_by_schedule(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            visits,pages = [],[]
            for i in range(19):
                n = i%17
                f = root/(str(n)+".ogg")
                f.write_bytes(bytes([n]))
                meta = dict(event=str(i),request=str(n),source_sha256=sut.v.sha(f),scene_ready="False")
                visits.append(dict(meta, path=str(f), label="voice", runtime_confirmed="False", samples="80000", pages="2"))
                for frame in (0,10+i):
                    pages.append(dict(meta, local_frame=str(frame), ja="音", zh="声", retrigger="False", human_approved="False"))
            tables = {m.VISITS:visits,m.WORDS:pages}
            result = sut.ui.listening(root,tables)
            self.assertEqual(len(result),17)
            self.assertEqual([v["pages"][-1][0] for v in result[0]["variants"]],[10,27])
            for bad in (dict(local_frame="0"),dict(local_frame="50"),dict(human_approved="True"),dict(retrigger="True")):
                with self.assertRaises(ValueError):
                    sut.ui.listening(root,{m.VISITS:visits,m.WORDS:pages[:-1]+[dict(pages[-1],**bad)]})
            with self.assertRaises(ValueError):
                sut.ui.listening(root,{m.VISITS:[dict(visits[0],scene_ready="True")]+visits[1:],m.WORDS:pages})
