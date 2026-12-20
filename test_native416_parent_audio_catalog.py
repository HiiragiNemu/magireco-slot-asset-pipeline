import unittest

from tools.frida_runtime_probe import audit_native416_parent_audio_catalog as cat


class ParentIndex(unittest.TestCase):
    def test_file_name_is_not_a_play_list(self):
        for raw, names, expected in (
                ("", [], "CONTROL_ONLY"), ("", ["a"], "EXPAND"), ("a", ["a"], "SAME"),
                ("a", ["b"], "WRONG"), ("b", ["a", "b"], "PARTIAL"), ("a", ["a", "a"], "PARTIAL")):
            self.assertEqual(cat.relation(raw, names), expected)
        with self.assertRaises(ValueError):
            cat.relation("a", [])

    def test_silent_controls_do_not_move_later_positions(self):
        event = dict(sound_count="3", sound_request_ids="12;31;45", ogg_names=";x;")
        rows = [dict(sound_order=str(i), request_id=q, ogg_name=name)
                for i, (q, name) in enumerate(zip(("12", "31", "45"), ("", "x", "")))]
        cat.positions(event, rows)
        for subset in (rows[1:], rows[::-1], [rows[0], rows[1], rows[0]]):
            with self.assertRaises(ValueError):
                cat.positions(event, subset)

    def test_same_leaf_can_have_different_parents_or_repeats(self):
        positions = [dict(parent=p, index=k, leaf=1103) for p, k in [(2, 0), (3, 0), (3, 2)]]
        self.assertEqual(len(cat.indexed(positions, "parent", "index")), 3)
        with self.assertRaises(ValueError):
            cat.indexed(positions, "leaf")

    def test_wrong_parent_sound_cannot_override_play(self):
        c = dict(leaf_request_id="2009", start_ms="0", reqdata_type="31", smz_media="a",
                 leaf_sound_code="8806", leaf_code_name="b", duration_ms="5654",
                 smz_matches_leaf_request="yes", ogg_name="snd_08806_bank32_ogg_09726.ogg")
        op = dict(u32_20="2009", u32_03="0", u32_00="31", u32_02="1", smz_media="a")
        label = dict(first_smz_media="a", duration_ms_u32="5654", code_name="b")
        cat.bind(c, op, label)
        for change in (dict(leaf_request_id="2010"), dict(ogg_name="snd_08830_bank15_ogg_09750.ogg"),
                       dict(ogg_name="snd_08806_bank15_ogg_09726.ogg"), dict(start_ms="280"),
                       dict(duration_ms="0")):
            with self.assertRaises(ValueError):
                cat.bind(c | change, op, label)
