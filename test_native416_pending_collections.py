import unittest

from tools.frida_runtime_probe import audit_native416_pending_collections as m


class PendingMaterial(unittest.TestCase):
    def test_strict_payload_comparison(self):
        self.assertEqual(m.compare_packets([b"a", b"b"], [b"xa", b"b"], b"x"), 1)
        for out in ([b"ya", b"b"], [b"xa", b"b", b"c"], [b"b", b"a"]):
            with self.assertRaises(ValueError):
                m.compare_packets([b"a", b"b"], out, b"x")

    def test_unknown_avc_extension(self):
        block = bytes.fromhex("014d400dffe100016701000168")
        atom = (len(block)+8).to_bytes(4, "big")+b"avcC"+block
        self.assertEqual(m.codec_prefix(atom), bytes.fromhex("00000001670000000168"))
        for raw in (atom+atom, atom[:-1], atom[:-1]+b"z"):
            with self.assertRaises(ValueError):
                m.codec_prefix(raw)

    def test_same_colour_is_not_alpha_proof(self):
        src = dict(source_sha256="X", path="a.mp4", official_name="a", dgm_name="a")
        db = {"X": [dict(name="b", path="b.mp4"), dict(name="a", path="a.mp4")]}
        self.assertEqual(m.match(src, db)["name"], "a")
        with self.assertRaises(ValueError):
            m.match(dict(src, path="b.mp4"), db)

    def test_labels_use_milliseconds(self):
        self.assertEqual(m.timestamp(3661009), "01:01:01,009")
