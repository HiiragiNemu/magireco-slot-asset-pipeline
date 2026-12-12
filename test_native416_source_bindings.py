from pathlib import Path
import tempfile
import unittest

from tools.frida_runtime_probe import audit_native416_source_bindings as b
from tools.frida_runtime_probe.build_native416_static_source_universe import extract_dgm_names
from tools.frida_runtime_probe.native416_resource_names import motion_hosts, z2d_sites


def ref(name, typ=20):
    label = name.encode("ascii")+b".z2d\0"
    return typ.to_bytes(4, "little")+bytes([len(label)])+label


def packet(kind, value):
    size = 24+len(value)
    return kind+size.to_bytes(4, "big")+b"\0\x18"+bytes(22)+value


class ResourceNames(unittest.TestCase):
    def test_numeric_size_byte_and_actual_digit_in_name(self):
        names = ["ac1103_1on_c017_c018_c019_c020_c012_fukkatu_win",
                 "ac1104_1on_c021_c022_c023_c024_c025_c026_fukkatu_win",
                 "ER_MDL_I-D", "9abc", "0123", "_long_"+"x"*54]
        self.assertEqual(ref(names[0])[4], ord("4"))
        self.assertEqual(ref(names[1])[4], ord("9"))
        self.assertEqual(motion_hosts(b"".join(ref(n) for n in names)), names)
        for size in (45, 48, 57, 65, 90, 95, 97, 122):
            name = "0"+"x"*(size-6)
            buf = ref(name)
            self.assertEqual(list(z2d_sites(buf, motion=True)), [(name, 5, 4)])

    def test_motion_requires_exact_length_and_type(self):
        normal = ref("ac0005")
        for data in (ref("ac0005", 21), normal[:4]+b"\x07"+normal[5:], normal[5:],
                     ref("unexpected.space"), ref("bad name"), b".z2d\0"):
            with self.assertRaises(ValueError):
                motion_hosts(data)
        self.assertEqual(motion_hosts(b"object.z2d_copy\0"), [])
        self.assertEqual(list(z2d_sites(ref("entry", 1), motion=False)), [("entry", 5, 5)])

    def test_ambiguous_size_never_inferred_in_declaration(self):
        # Size 58 (':') is outside the token; the first real byte 57 ('9')
        # would also describe a shorter token without a Type20 anchor.
        name = "9"+"x"*52
        with self.assertRaises(ValueError):
            list(z2d_sites(ref(name), motion=False))
        self.assertEqual(motion_hosts(ref(name)), [name])

    def test_bracketed_and_sized_reference_are_one_movie(self):
        n = b"ac6004_at_hat_battle_uwatsuruno_title_sub_lv.dgm"
        self.assertEqual(len(n), 48)
        blob = b"["+n+b"]\0"+bytes([len(n)])+n+b"\0"
        self.assertEqual(extract_dgm_names(blob), [n[:-4].decode()])
        self.assertEqual(extract_dgm_names(b"0"+n+b"\0"), ["0"+n[:-4].decode()])
        self.assertEqual(extract_dgm_names(b"[0"+n+b"]\0"+blob),
                         ["0"+n[:-4].decode(), n[:-4].decode()])

    def test_never_alias_equal_color_alone(self):
        prefix = b"\x00\x00\x01\xb3"
        frame = packet(b"CRID", b"")+packet(b"@SFV", prefix+b"color")
        a = b.fingerprint(frame+packet(b"@ALP", prefix+b"alpha A"))
        c = b.fingerprint(frame+packet(b"@ALP", prefix+b"alpha B"))
        self.assertEqual(a["color_sha256"], c["color_sha256"])
        self.assertNotEqual(a["visual_sha256"], c["visual_sha256"])
        self.assertNotEqual(a["raw_sha256"], c["raw_sha256"])
        with self.assertRaises(ValueError):
            b.fingerprint(frame)

    def test_reference_resolution_does_not_promote_media(self):
        item = dict(owner="AT", selected_event="", same_usm_selected=[], hosts=[],
                    same_usm=["linked"], linked_picture_candidates=["linked"], type3=[])
        self.assertEqual(b.hold_reason(item, {}), "IDENTICAL_USM_HAS_NAMED_EDGE")
        self.assertEqual(b.hold_reason(dict(item, same_usm=[]), {}), "IDENTICAL_PICTURE_CHECK_SOUND")
        self.assertEqual(b.hold_reason(dict(item, owner="ac6004", selected_event="test"), {}), "QUARANTINE")
        self.assertEqual(b.hold_reason(dict(item, hosts=["host"]), {}),
                         "HOST_WITHOUT_DIRECT_TYPE3_CHECK_NESTING_OR_SELECTION")

    def test_report_is_immutable(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/"report"
            row = dict(name="test", owner="ac0005", owner_state="HUMAN_PLAYBACK_REQUIRED", hosts=[],
                       type3=[], selected_event="", recovered_parent=False, other_picture_members=[])
            b.persist(out, dict(render_allowed=False), [row])
            self.assertEqual(len(list(b.media.rows(out/"NO_DIRECT_EDGE.csv"))), 1)
            self.assertEqual(len(list(b.media.rows(out/"REVIEW_SCOPE_CHECK.csv"))), 1)
            self.assertFalse(b.load(out/"SUMMARY.json")["render_allowed"])
            with self.assertRaises(ValueError):
                b.persist(out, {}, [row])
