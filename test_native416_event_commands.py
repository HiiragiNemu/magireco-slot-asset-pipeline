import struct
import unittest

from tools.frida_runtime_probe import audit_native416_event_commands as a


def words(target, code, self_id=72):
    return (target, 1, code, 0)+(0,)*16+(self_id, 0xffffffff, 0, 0)


class EventCommandsTests(unittest.TestCase):
    def test_stop_channels_and_slots_are_not_the_same_index(self):
        a72 = a.decode_operation(words(1020, 0x40000002), 72)
        a73 = a.decode_operation(words(1016, 0x40000002, 73), 73)
        self.assertEqual(a72["nominal_channels_0"], "2|3|4|5|6|7|8|9")
        self.assertEqual(a73["nominal_slots_1"], "4|5|6|7|8|9|10")
        self.assertEqual(a.decode_operation(words(0, 2), 72)["nominal_slots_1"], "1")
        self.assertEqual(a.decode_operation(words(0, 4), 72)["nominal_slots_1"], "")
        self.assertEqual(a.decode_operation(words(0, 0x40000004), 72)["operation"], "OP4_MASK")
        for w in (words(0, 0x40000002), words(1020, 7), words(1, 2, 4), words(64, 2)):
            with self.assertRaises(ValueError):
                a.decode_operation(w, 72)

    def test_selector_routes_bind_on_key_not_array_position(self):
        row = dict(base_name="a", row_index="1", selector_raw="7", kind="12", scene_name="s", route_status="ok",
                   code_ascii_le="12345678", code_hex="0x3837363534333231", event_info_index="906")
        index, visits = a.route_index([row, dict(row, row_index="2")], {"b": {}}, {"a": "b"})
        self.assertEqual(index["12345678"], ("906", "a", "s"))
        self.assertEqual(visits["12345678"], ["12:1:7", "12:2:7"])
        for bad in (row, dict(row, row_index="2", event_info_index="3"), dict(row, code_hex="0x0")):
            with self.assertRaises(ValueError):
                a.route_index([row, bad], {"a": {}}, {})

    def test_stop_only_snd_record_is_not_an_empty_event(self):
        anim = struct.pack("<4s5I", b"ANIM", 24, 0, 1, 1, 0)
        token = bytes.fromhex("57946E3330DEE2AC")
        snd = struct.pack("<4sI8sIII", b"SND_", 28, token, 2, 0, 0)
        block = struct.pack("<4sII", b"EVT_", 64, 2)+anim+snd
        record = dict(root="ac5102", overlay_count="0", primary_animation="ac5102_005",
                      main_animations="ac5102_005", sound_count="1", event_key="abcdefgh",
                      event_index="7142", sound_request_ids="72")
        item = dict(record, sound_order="0", hash_le_hex=token.hex().upper(), code_name="stop", request_id="72",
                    snd_values="862884951;2900549168;2;0;0")
        names = [b"ac5102", b"ac5102_005"]
        bound, other = a.bind_event(record, block, names, [item], {item["hash_le_hex"]: 72}, {72: "stop"})
        self.assertEqual((bound, other), ([(72, "57946E3330DEE2AC", 36)], []))
        for changed in (block[:-1], block[:-1]+b"\x01", block.replace(b"SND_", b"NO__")):
            with self.assertRaises(ValueError):
                a.read_event(changed, names, record)
        with self.assertRaises(ValueError):
            a.bind_event(record, block, names, [], {}, {})

    def test_play_requires_channel_delay_leaf_and_filename(self):
        w = words(7, 1, 203)
        leaf = dict(sound_id="15000", request="203", start_ms="0", bus="VOICE",
                    ogg_name="snd_15000_bank08_ogg_00017.ogg")
        slots = {15000: (2, 17, 8)}
        self.assertEqual(a.match_play(leaf, w, slots)["bus"], "VOICE")
        for change in (dict(request="204"), dict(start_ms="1"), dict(ogg_name="other")):
            with self.assertRaises(ValueError):
                a.match_play(dict(leaf, **change), w, slots)
        with self.assertRaises(ValueError):
            a.match_play(leaf, words(8, 1, 203), slots)
