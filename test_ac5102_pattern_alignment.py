import struct
import unittest

from tools.frida_runtime_probe import audit_ac5102_pattern_alignment as m


class PatternTests(unittest.TestCase):
    def test_limit_includes_terminator(self):
        blob = struct.pack("<6Q", 0, 32768, 0, 0, 0, 256) + bytes(48)
        read = lambda a, n: blob[a:a+n]
        self.assertEqual(len(m.table(read, 0, 1)), 1)
        with self.assertRaises(ValueError):
            m.table(read, 0, 0)
        with self.assertRaises(ValueError):
            m.table(read, 49, 1)

    def test_record_relation_is_independent_of_audio_start(self):
        records = [(0, 128, 65536, 788, 0, 256), (73, 128, 65537, 86, 0, 256),
                   (0, 128, 65538, 798, 0, 256)]
        site = dict(kind="renda_004", before=68)
        sounds = [dict(bus="SE", slot=25, start=108800), dict(bus="VOICE", slot=29, start=108800)]
        self.assertEqual(m.validate(4, records, site, sounds), 5)
        with self.assertRaises(ValueError):
            m.validate(4, records, dict(site, kind="oshite_001"), sounds)
        sounds[1]["start"] = 73*1600
        with self.assertRaises(ValueError):
            m.validate(4, records, site, sounds)

    def test_control_pair_not_a_clock(self):
        pair = [(0, 256, 65537, 0, 0, 256), (0, 256, 65538, 0, 0, 256)]
        self.assertEqual(m.validate(7, pair, None, []), "")
        with self.assertRaises(ValueError):
            m.validate(7, pair[::-1], None, [])
