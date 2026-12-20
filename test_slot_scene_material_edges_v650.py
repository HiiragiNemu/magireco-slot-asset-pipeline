from unittest import TestCase

from tools.frida_runtime_probe import slot_scene_material_edges_v650 as edges


class SceneMaterialEvidence(TestCase):
    def test_overlap_gap_and_tail_are_independent(self):
        w = edges.window([dict(first=0,end=49),dict(first=44,end=100),dict(first=110,end=171)],150)
        self.assertEqual((w["overlap_in_parent"], w["missing_in_parent"], w["beyond_parent"]), (5,10,21))
        self.assertTrue(w["no_loop_inference"])

    def test_missing_clock_never_becomes_zero(self):
        self.assertEqual(edges.timed("", 100, 1)["sample"], "")
        self.assertEqual(edges.timed(0, 100, 1)["sample"], 0)
        self.assertEqual(edges.timed(36*1600, 348126, 180)["past_parent"],117726)
        with self.assertRaises(ValueError):
            edges.timed(-1, 200, 30)

    def test_parent_binding_and_old_zero(self):
        cut = dict(event="ac6002_014",role="primary",sha256="s",address="a",cut_frames="319",cut_offset="0")
        h = dict(cut,host="h",calls="1",layout_delta="0",status="STRUCTURAL_KEY",
                 start="232",fields="[232]",flags="[1]",key_offset="8")
        rec = dict(event="ac6002_014",host="h",bus="VOICE",type3_sha256="s",type3_address="a",
                   parent_frames=319, runtime_motion_match=False,approve=False,
                   predicted_frame=232,legacy_frame=0,motion=dict(offset=8,fields=[232],flags=[1]))
        self.assertEqual(edges.callback(rec, h, cut),232*1600)
        for k,v in (("role","secondary"),("start","0"),("cut_offset","1"),("key_offset","9"),("calls","0")):
            with self.assertRaises(ValueError):
                edges.callback(rec,dict(h,**{k:v}),cut)
        with self.assertRaises(ValueError):
            edges.callback(rec,h,dict(cut,sha256="elsewhere"))
        missing=dict(rec,motion=None,comparison="NO_INLINE_KEY",predicted_frame="")
        self.assertEqual(edges.callback(missing,dict(h,status="NO_KEY",start="",key_offset=""),cut),"")
        with self.assertRaises(ValueError):
            edges.callback(missing,h,cut)

    def test_untimed_text_and_wordless_rows(self):
        blank=dict(calls="0",request="",origin="EMPTY_NO_CALL")
        self.assertEqual(edges.caption_scope(blank,None),"EMPTY")
        text=dict(blank,origin="EXACT",first="56",sha256="s")
        self.assertRaises(ValueError,edges.caption_scope,text,None)
        bound=dict(page="2",first="56",host_sha256="s",retrigger="False")
        self.assertEqual(edges.caption_scope(text,bound),"CONTINUATION")
        with self.assertRaises(ValueError):
            edges.caption_scope(text,dict(bound,retrigger="True"))
        with self.assertRaises(ValueError):
            edges.caption_scope(dict(text,calls="1",request="1234"),bound)

    def test_time_order_not_character_sort_order(self):
        lines={(e,"Z"):dict(first="6") for e in ("A","B")}
        lines["A","A"]=dict(first="58")
        lines["A","B"]=dict(first="")
        self.assertEqual([x for x,v in sorted(lines.items(),key=edges.page_order)],
                          [("A","Z"),("A","A"),("A","B"),("B","Z")])

    def test_multiple_parents_one_source(self):
        row=dict(owner="ac2203",name="win",source_sha256="a",events="e1|e2",assessment="BOTH_CONTEXTS")
        use=dict(identity="key",role="primary",held="False",event="e1",coexists_416="")
        other=dict(use,event="e2",coexists_416="base")
        res,=edges.contexts({"key":row},[use,other])
        self.assertEqual(res["reason"],"MIXED_WITH_416")
        self.assertFalse(res["standalone"])
        for bad in ([use], [other,other], [use,other,other], [use,dict(other,held="True")]):
            with self.assertRaises(ValueError):
                edges.contexts({"key":row},bad)

    def test_shared_button_is_not_a_story(self):
        row=dict(owner="ac8002",name="button",source_sha256="a",events="u|v",assessment="HELD_CALLER")
        first=dict(identity="key",role="secondary",held="True",event="u",coexists_416="")
        second=dict(first,event="v",held="False")
        item,=edges.contexts({"key":row},[first,second])
        self.assertFalse(item["render"])
        self.assertEqual(item["held"],"u")
        with self.assertRaises(ValueError):
            edges.contexts({"key":row},[dict(first,held="False"),second])
