import unittest
import numpy as np
from tools.frida_runtime_probe import audit_native416_review_audio_equivalence as audit


class AudioEqualityTests(unittest.TestCase):
    def test_short_final_block(self):
        short, long = b"\0", b"\2"
        for pair, length in [([short, short], 128), ([short, long], 576),
                             ([long, short], 576), ([long, long], 1024)]:
            self.assertEqual(audit.demux_delta(pair, length-128), -128)
            self.assertEqual(audit.demux_delta(pair, length-127), length-127)
            with self.assertRaises(ValueError):
                audit.demux_delta(pair, length)

    def test_packets_not_just_concatenated_bytes(self):
        def key(parts, end=128, comment=b"tags"):
            pages = [(0, 0, [b"ident"]), (1, 0, [comment, b"setup"]), (2, end, parts)]
            return audit.packet_key(pages, end)
        ref = key([b"ab", b"cd"])
        self.assertNotEqual(ref, key([b"a", b"bcd"]))
        self.assertNotEqual(ref, key([b"ab", b"cd"], 129))
        self.assertEqual(ref, key([b"ab", b"cd"], comment=b"other"))

    def test_stereo_frame_including_very_quiet_tail(self):
        a = np.zeros((10, 2), dtype="<f4")
        b = a.copy()
        self.assertTrue(audit.comparison(a, b)["exact"])
        b[9, 0] = 1e-8
        edge = audit.comparison(a, b)
        self.assertEqual((edge["first"], edge["last"], edge["changed_samples"]), (9, 9, 1))
        self.assertFalse(edge["exact"])
        with self.assertRaises(ValueError):
            audit.comparison(a, b[:-1])
