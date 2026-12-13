import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_native416_vorbis_origin as v


def tiny(last=1100):
    return (v.page(300, 0, 2, 0, b"\1", b"h")+
            v.page(300, 1, 0, 0, b"\1\1", b"ch")+
            v.page(300, 2, 4, last, b"\1\1\1\1", b"\0\0\x0a\x06"))


class VorbisOrigin(unittest.TestCase):
    def test_page_crc_and_complete_packet(self):
        self.assertEqual(v.crc(b"123456789"), 0x89A1897F)
        alt = tiny()[:-1]+b"\0"
        for blob in (tiny()[:-1], alt, tiny()+tiny(), tiny()[1:]):
            with self.assertRaises(ValueError):
                v.unwrap(blob)
        bad = v.page(300, 2, 4, 1599, b"\xff", bytes(255))
        with self.assertRaises(ValueError):
            v.unwrap(tiny()[:-35]+bad)

    def test_two_header_gate(self):
        for b in (b"", b"\x01vorbis"+bytes(23)):
            with self.assertRaises(ValueError):
                v.modes([b, b"\x03vorbis", b"\x05vorbis"])

    def test_repage_no_packet_change(self):
        raw = tiny()
        sn, ps = v.unwrap(raw)
        result = v.clock(ps, (256, 2048))
        self.assertEqual(result, dict(pages=3, packets=4, first_overlap=128, available=1728, trim=628, eos=1100))
        new = v.repage(raw, sn, ps, result)
        _, pages = v.unwrap(new)
        self.assertEqual([t[1] for t in pages], [0, 0, 128, 1100])
        self.assertEqual([t for _, _, xs in pages for t in xs], [t for _, _, xs in ps for t in xs])
        with self.assertRaises(ValueError):
            v.repage(raw, sn, ps, result | dict(first_overlap=129))

    def test_long_second_window(self):
        _, pages = v.unwrap(tiny())
        pages[-1] = (0, 1500, [b"\0", b"\x0a", b"\x06"])
        self.assertEqual(v.clock(pages, (256, 2048))["first_overlap"], 576)
        for content in ([b"\0", b"\x02", b"\x06"], [b"\0", b"\x0a", b"\x02"], [b"\0", b"\1", b"\x02"]):
            with self.assertRaises(ValueError):
                v.clock(pages[:2]+[(0, 1500, content)], (256, 2048))

    def test_eos_only_trims_last_block(self):
        for length in (704, 0, 1729):
            with self.assertRaises(ValueError):
                v.clock(v.unwrap(tiny(length))[1], (256, 2048))

    def test_untrimmed_reconstruction_does_not_insert_silence(self):
        for n in (1100, 729):
            raw = tiny(n)
            sn, ps = v.unwrap(raw)
            timing = v.clock(ps, (256, 2048))
            full = np.arange(1856*2, dtype="f").reshape(1856, 2)
            correct = full[128:128+n]
            old = full[128:n] if n == 1100 else full[128:]
            with patch.object(v, "decode", side_effect=[old, full, correct, correct]):
                wave, proof = v.recover(raw, timing, sn, ps)
                self.assertTrue(np.array_equal(wave, correct))
                self.assertEqual(proof["demux_delta"], -128 if n == 1100 else 999)
            for inputs in [(old, full, full[:n], full[:n]), (old, full, correct, correct+1)]:
                with self.assertRaises(ValueError), patch.object(v, "decode", side_effect=inputs):
                    v.recover(raw, timing, sn, ps)

    def test_conflicting_origin_or_multiple_streams(self):
        raw = tiny()
        _, p = v.unwrap(raw)
        for prefix in [v.page(300, 2, 0, 129, b"\1\1", b"\0\0"),
                       v.page(310, 2, 0, 128, b"\1\1", b"\0\0")]:
            sub = raw[:p[-1][0]]+prefix+v.page(300, 3, 4, 1100, b"\1\1", b"\x0a\x06")
            with self.assertRaises(ValueError):
                v.clock(v.unwrap(sub)[1], (256, 2048))
