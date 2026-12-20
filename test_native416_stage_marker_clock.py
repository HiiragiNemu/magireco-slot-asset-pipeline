import unittest
from tools.frida_runtime_probe import audit_native416_stage_marker_clock as audit


class MarkerTests(unittest.TestCase):
    def test_raw_record_integrity(self):
        raw = dict(marker_name="ac4920_stc", marker_time_ms="280",
                   marker_raw_hex="180100006163343932305F737463"+"00"*22)
        self.assertEqual(audit.marker(raw), 280)
        for key, value in (("marker_name", "ac4906_stc"), ("marker_time_ms", "281"),
                           ("marker_raw_hex", raw["marker_raw_hex"][:-1]+"1")):
            with self.assertRaises(ValueError):
                audit.marker(raw | {key: value})

    def test_end_exclusive_and_no_floor_claim(self):
        self.assertFalse(audit.fits(4000, 120)["as_ms"])
        a = audit.fits(280, 120)
        self.assertEqual((a["samples_if_ms"], a["containing_frame"], a["next_frame"], a["next_tick60"]),
                         (13440, 8, 9, 17))
        self.assertFalse(a["as_tick60"])
        self.assertTrue(a["as_ms"])
        self.assertEqual(audit.fits(300, 120)["next_frame"], 9)

    def test_stop_not_play_or_generic_control(self):
        for op, arg, result in ((2, 31, True), (2, 32, False), (1, 31, False), (4, 31, False),
                                (0x40000002, 0x80000000, True), (0x40000002, 0x7fffffff, False),
                                (0x40000004, 0x80000000, False)):
            self.assertEqual(audit.stop32(dict(u32_02=str(op), u32_00=str(arg))), result)
