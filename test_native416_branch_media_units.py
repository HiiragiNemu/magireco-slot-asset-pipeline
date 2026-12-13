import struct
import unittest

from tools.frida_runtime_probe import audit_native416_branch_media_units as units


class MediaUnitChecks(unittest.TestCase):
    def test_position_difference_is_not_unique_material(self):
        base = list(range(30))
        edit = base*2+[29]*60
        key = (base*4)[:100]
        result = units.difference(edit, key)
        self.assertEqual((result["first_difference"], result["differing"]), (60, 39))
        self.assertEqual((result["missing_unique_in_edit"], result["unique_outside_cut"]), (0, 0))
        self.assertEqual(result["unrepresented_in_cut"], 20)
        with self.assertRaises(ValueError):
            units.difference([], key)

    def test_identical_source_shortened_but_tail_hold_retained(self):
        base = list(range(150))
        calc = units.difference(base+[149]*83, base+base[-30:])
        self.assertEqual((calc["differing"], calc["unrepresented_in_cut"]), (29, 53))
        self.assertEqual(calc["missing_unique_in_edit"], 0)
        self.assertEqual(units.difference(base[:100], base)["missing_unique_in_edit"], 50)

    def test_type_one_does_not_loop(self):
        payload = struct.pack("<I7f4B", 1, 0, 29, 0, 29, 0, 29, -1, 0, 1, 1, 0)
        data = struct.pack("<II", 0, len(payload))+payload
        cut = dict(address="0x0", cut_frames="100", event="x", sha256=units.sha(data))
        key = dict(cut, cut_offset="0", start="0", cut="x", scene="x", key_offset="12",
                   flags="[0,1,1]", fields="[0,29,0,29,0,29,-1]", frames="30", loop="0", status="STRUCTURAL_KEY")
        self.assertEqual(units.origin(key, cut, data), list(range(30))+[29]*70)
        for bad in [dict(flags="[0,2,1]"), dict(cut_frames="99"), dict(scene="y"), dict(key_offset="8")]:
            with self.assertRaises(ValueError):
                units.origin(dict(key, **bad), cut, data)

    def test_same_picture_distinct_dialogue_and_relative_times(self):
        part = dict(pairs_sha256="visual", start="2", end="30", hold="2")
        cue = dict(start="3200", samples="100", bus="VOICE", pcm_sha256="one")
        sig = units.signature([part], [cue], ["a"])
        same = units.signature([dict(part, start="4", end="32")], [dict(cue, start="6400")], ["a"])
        self.assertEqual(sig, same)
        for new, text in [(dict(cue, pcm_sha256="two"), "a"), (cue, "b"), (dict(cue, start="3201"), "a")]:
            other = units.signature([part], [new], [text])
            self.assertEqual(sig["picture"], other["picture"])
            self.assertNotEqual(sig["presentation"], other["presentation"])

    def test_unreported_route_gap_rejected(self):
        row = dict(group="7", row="0", family="ac7206", selectors="[1,2]", events="a>b", deferred="")
        events = {k: dict(family="ac7206", routes="0:"+str(i)) for i, k in enumerate("ab", 1)}
        with self.assertRaisesRegex(ValueError, "route coverage"):
            units.routes([row], events, ["a"])
        with self.assertRaisesRegex(ValueError, "unordered"):
            units.routes([dict(row, selectors="[2,1]")], events, ["a", "b"])
