import json
from pathlib import Path
import tempfile
import unittest

from tools.frida_runtime_probe import material_compare_v638 as ui
from tools.frida_runtime_probe import material_positions_v637 as positions


def call(**change):
    fields = dict(family="ac0902", event="ac0902_530", scene="ac0902_530", cut="ac0902_530",
                  cut_offset="0", cut_frames="116", address="x", role="primary", status="STRUCTURAL_KEY",
                  host="ac0902_serifu_3on_L_ari_cosB_ang1", element="0x70000000",
                  source="layer", authored="layer", width="232", height="232", source_frames="60",
                  layout_frames="60", identity="main:726", blend="0", opacity="1.0", first="0", end="60")
    return dict(fields, **change)


class PositionTest(unittest.TestCase):
    def test_left_entry_requires_explicit_first_element(self):
        self.assertEqual(positions.decide(None,call()),positions.STANDALONE)
        for kw in [dict(first="60"),dict(element="0x70000001"),dict(host="ac0902_serifu_3on_R_role")]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                positions.decide(None,call(**kw))

    def test_local_before_and_after(self):
        intro = call(first="0",end="56")
        lp = call(first="56",end="116",element="0x70000001")
        self.assertEqual(positions.decide(intro,lp),positions.FOLLOW)
        for kw in [dict(host="other"),dict(event="another"),dict(first="55"),dict(cut_frames="117")]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                positions.decide(intro,dict(lp,**kw))

    def test_position_keys_and_visible_interval(self):
        z = call()
        src = dict(identity=z["identity"],name="layer",hosts=z["host"],frames="60",size="232x232")
        self.assertEqual(len(positions.binding(src,[z])),1)
        for entries in [[z,z],[call(first="-1",end="59")],[call(status="CHILD_ONLY")],[call(width="256")],
                        [call(end="59")],[call(host="different")],[call(cut_frames="59")]]:
            with self.assertRaises(ValueError):
                positions.binding(src,entries)

    def test_untimed_is_not_absent(self):
        self.assertEqual(positions.reason(3,1,True),"ALSO_FIRST")
        self.assertEqual(positions.reason(0,0,True),"NAMED_NOT_TIMED")
        self.assertEqual(positions.reason(0,0,False),"UNPLACED")
        self.assertEqual(positions.reason(3,0,True),"FOLLOW_ONLY_IN_TABLE")
        with self.assertRaises(ValueError):
            positions.reason(0,1,False)


class SourceDesk(unittest.TestCase):
    def test_script_text_escapes_close_tag(self):
        payload = [{"label":"</script><script>1</script>"}]
        safe = ui.encoded(payload)
        self.assertNotIn("<",safe)
        self.assertEqual(json.loads(safe),payload)

    def test_paths_resolve_to_file_without_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            view = root/"desk"
            view.mkdir()
            src = root/"层 1#2.mp4"
            src.write_bytes(b"fixture")
            self.assertEqual(ui.path_to(view,src),"../%E5%B1%82%201%232.mp4")
            self.assertEqual(list(view.iterdir()),[])
            with self.assertRaises(ValueError):
                ui.path_to(view,root/"absent.mp4")

    def test_wide_group_is_independent_of_main_track(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            name = "ac0902_serifu_fer_cosA_ang1"
            paths = [root/(name+suffix+".mp4") for suffix in ("","_LP")]
            for p in paths:
                p.write_bytes(b"fixture")
            x = dict(group="WIDE",name=name,intro_path=str(paths[0]),loop_path=str(paths[1]),
                     independent_left="12",following="25",dims="264x232",first_frames="69",loop_frames="60")
            out = ui.record(x,{},root)
            self.assertEqual((out["frame"],out["group"],out["frames"]),(-1,"wide",[69,60]))
            self.assertIn("菲莉希亚",out["title"])
            with self.assertRaises(ValueError):
                ui.record(x,{name:{}},root)
            with self.assertRaises(ValueError):
                ui.record(dict(x,loop_path=str(paths[0])),{},root)
