import struct
import unittest

from tools.frida_runtime_probe import audit_native416_pending_mana_audio as audio


def box(tag, payload=b""):
    return struct.pack(">I4s", 8+len(payload), tag)+payload


class EmbeddedTest(unittest.TestCase):
    def test_presentation_clock_not_just_header_duration(self):
        def table(pairs):
            return box(b"ctts", struct.pack(">II", 0, len(pairs))+
                       b"".join(struct.pack(">II", *p) for p in pairs))
        # DTS order is not picture order. Edited PTS are 0, 1024, 512.
        audio.presentation(table([(1, 1536), (1, 2048), (1, 1024)]), 3, 1536, 512)
        for bad in ([(1, 1536), (1, 2048), (1, 1536)], [(2, 1536)], [(4, 1536)]):
            with self.assertRaises(ValueError):
                audio.presentation(table(bad), 3, 1536, 512)

    def test_handler_not_inferred_from_movie_bytes(self):
        data = box(b"mdat", b"soun")+box(b"moov", box(b"free"))
        self.assertEqual(audio.one(data, b"moov"), box(b"free"))
        for bad in (data+data, data[:-1], data+b"x", bytes(8)):
            with self.assertRaises(ValueError):
                audio.one(bad, b"moov")

    def test_nonzero_tracks_are_counted_in_stereo_positions(self):
        raw = struct.pack("<8i", 0, 0, 1, -7, 0, 4, 0, 0)
        q = audio.verify_samples(raw, raw, 4)
        self.assertEqual((q["nonzero"], q["first"], q["end"]), (2, 1, 3))
        self.assertIsNone(audio.verify_samples(bytes(8), bytes(8), 1)["end"])
        for src, n in [(raw[:-1], 4), (bytes(32), 4), (raw, 5)]:
            with self.assertRaises(ValueError):
                audio.verify_samples(src, raw, n)

    def test_bad_packet_or_missing_alpha(self):
        for buf in (b"", b"CRID", b"CRID"+bytes(44)):
            with self.assertRaises(ValueError):
                audio.packets(buf, 1)
