import struct
import unittest

from tools.frida_runtime_probe import audit_ac5101_card_dispatch as card


class CardDispatchTests(unittest.TestCase):
    def test_non_sound_signal_consumes_exact_record_once(self):
        record = bytes.fromhex(
            "280000000943616c6c6261636b0000003b083a39855a27a8ffffffffffffffff"
            "0000000000000000000000000001000000000000010000000000000005000000"
            "520009000000000000000000010000000000a041000000000963616c6c536967"
            "6e000000253af8c01d7ca47801000000020000000540544732000000")
        reader = card.proj.nodes.Reader(record+b"tail", 0)
        card.proj.call_sign(reader, ("@TG2", 20), 360)
        self.assertEqual(reader.fixed(4), b"tail")
        for key in [("@TG1", 20), ("@TG2", 21), ("@TG2", 360)]:
            with self.assertRaises(ValueError):
                card.proj.call_sign(card.proj.nodes.Reader(record, 0), key, 360)
        for pos in range(len(record)):
            bad = bytearray(record)
            bad[pos] ^= 1
            with self.assertRaises(ValueError, msg=pos):
                card.proj.call_sign(card.proj.nodes.Reader(bytes(bad), 0), ("@TG2", 20), 360)

    def test_sparse_entry_and_keyed_result_are_not_the_same_scene(self):
        self.assertEqual(card.callback("ac5101_021", 0), (((5, 2), (6, 1), (70, 0)), (70, "@TG1", 0)))
        self.assertIn((22, 0), card.callback("ac5101_001", 0)[0])
        self.assertEqual(card.callback("ac5101_002", 5)[1], (6, "@TG2", 20))
        self.assertEqual(card.callback("ac5101_006", 5)[1], (6, "@TG2", 21))
        with self.assertRaises(ValueError):
            card.callback("ac5101_003", 2)

    def test_callback_cannot_be_smuggled_into_an_unbound_tree(self):
        # Only the header is needed: reject before reading any layer.
        tail = struct.pack("<4i13i", 1, 7, 1, 7, 5, 0, 2, 0, -1, -1, 0, 0, 0, 256, 1, 0, 0)
        payload = bytes(8)+struct.pack("<3i", 360, 0, 359)+b"\x02e\0\0"+tail
        data = b"GDB\x03"+struct.pack("<I", len(payload))+payload
        for signal, error in [(None, "tree size"), ((70, "@TG1", 0), "callback layer not bound")]:
            with self.assertRaisesRegex(ValueError, error):
                card.proj.hierarchy(data, "e", 360, {}, {"X": {}}, layout=((5, 1),), signal=signal)

    def test_keyed_line_vanishes_at_13_not_20_or_source_end(self):
        p = dict(parameter_id=19, value_type=2, reference_flag=0, load_flags=[0, 0, 0],
                 key_count=2, keys=[dict(time=12, value=1, curve_type=1), dict(time=13, value=0, curve_type=1)])
        stop = card.opacity_span(p, True)
        self.assertEqual(stop, 13)
        self.assertEqual(card.intervals(range(360), 0, 240, stop), [[0, 13, 0]])
        self.assertFalse(card.intervals(range(360), 240, 360, stop))
        for diff in (dict(load_flags=[1, 0, 0]), dict(keys=[p["keys"][0], dict(p["keys"][1], time=14)])):
            with self.assertRaises(ValueError):
                card.opacity_span(p | diff, True)

    def test_result_restarts_at_lp_and_flash_does_not_replay(self):
        motion = dict(fields=[0, 174]*3+[-1], flags=[0, 3, 1])
        seq = card.movie_clock(motion, 175, 85, False)
        self.assertEqual(card.intervals(seq, 85, 175, 360),
                         [[85, 175, 0], [175, 265, 0], [265, 355, 0], [355, 360, 0]])
        flash = dict(fields=[0, 29]*3+[-1], flags=[0, 2, 0])
        self.assertEqual(card.movie_clock(flash, 30, 0, True), list(range(30))+[None]*330)
        with self.assertRaises(ValueError):
            card.movie_clock(flash, 30, 0, False)

    def test_missing_name_stays_unbound_even_if_one_peer_fits(self):
        raw = dict(family="ac5101", event="A", role="primary", address="s", host="hero", element="m",
                   first="0", end="85", source="blank", status="NO_TABLE_NAME", identity="")
        peer = raw | dict(element="n", source="other", status="STRUCTURAL_KEY", identity="patch:78")
        saved = raw | dict(same_span="n:patch:78", peer_scope="SAME_SPAN", default_no_primitive="True",
                           runtime_remap="UNOBSERVED", substitute="False")
        self.assertEqual(card.missing_peer(raw, [raw, peer], saved), "patch:78")
        for change in (dict(substitute="True"), dict(same_span="m:patch:78"), dict(runtime_remap="PROVEN")):
            with self.assertRaises(ValueError):
                card.missing_peer(raw, [raw, peer], saved | change)
        with self.assertRaises(ValueError):
            card.missing_peer(raw, [raw, peer | dict(end="84")], saved)


if __name__ == "__main__":
    unittest.main()
