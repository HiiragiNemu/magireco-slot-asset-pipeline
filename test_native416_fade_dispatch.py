import struct
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_fade_dispatch as audit


class FadeDispatch(unittest.TestCase):
    def test_mask_is_not_a_zero_channel_or_a_group(self):
        slots = audit.control_slots
        self.assertEqual(slots(0, 0x8020, audit.MASK|4), (38, 48))
        self.assertEqual(slots(0, 0, 4), (1,))
        self.assertEqual(slots(0x3fc, 1, audit.MASK|2), (*range(3, 11), 33))
        self.assertEqual(slots(1, 1 << 31, audit.MASK|2), (1, 64))
        self.assertEqual(slots(63, 0, 2), (64,))
        for args in [(0, 0, audit.MASK|4), (0, 1, 4), (64, 0, 4), (0, 0, 1), (0, 1 << 32, audit.MASK|2)]:
            with self.assertRaises(ValueError):
                slots(*args)

    def test_extension_boundary_and_filter(self):
        w = (0, 0x8020, audit.MASK|4, 841) + (0,)*16 + (727, 0xffffffff, 2, 0)
        data = struct.pack("<24IHHII", *w, 0, 0, 2000, 1)
        row = dict(reqdata_offset_hex="0x0", request_id="727", reqdata_index="3",
                   fade_extra_hex=data[96:].hex().upper(), ducking_extra_hex="")
        end, cmd = audit.unpack_row(data, row, w)
        self.assertEqual((end, cmd["attr"], cmd["slots"], cmd["curve"]), (108, "OUT-Mute", "38|48", "LINE"))
        for raw, z in ((data[:-1], row), (data, row | {"request_id": "1"}),
                       (data, row | {"fade_extra_hex": ""}), (data, row | {"reqdata_offset_hex": "-1"})):
            with self.assertRaises(ValueError):
                audit.unpack_row(raw, z, w)

    def test_ducking_is_not_a_fade(self):
        w = (0, 0, 1) + (0,)*20 + (2,)
        data = struct.pack("<24I", *w) + bytes(range(40))
        row = dict(reqdata_offset_hex="0x0", fade_extra_hex="", ducking_extra_hex=data[96:].hex().upper())
        self.assertEqual(audit.unpack_row(data, row, w), (136, None))
        with self.assertRaises(ValueError):
            audit.unpack_row(data[:-1], row, w)

    def test_calc_includes_initial_step_not_a_hardware_stop(self):
        base = dict(start_raw=0, target_raw=0, curve="LINE", delay_ms=841, duration_ms=2000,
                    attr="OUT-Mute", slots="38|48")
        mute = audit.profile(base)
        self.assertEqual((mute["due_tick"], mute["intervals"], mute["updates_including_initial"]), (51, 120, 121))
        self.assertEqual(mute["terminal_calc_return"], 1)
        for ms in (500, 4000):
            off = audit.profile(base | dict(duration_ms=ms, attr="OUT-Off", slots="1"))
            self.assertEqual(off["terminal_calc_return"], 0)
            self.assertEqual(off["exact_stop_sample"], "")
            self.assertEqual(off["observed_active"], "UNKNOWN")
        for diff in (dict(attr="OUT-Pause"), dict(target_raw=1), dict(slots="1"), dict(duration_ms=1000)):
            with self.assertRaises(ValueError):
                audit.profile(base | diff)

    def test_source_overlap_is_half_open_and_not_necessarily_signal(self):
        wave = np.zeros((10, 2))
        wave[7, 1] = -0.5
        a = audit.window(wave, 7, 8)
        self.assertEqual((a["after_start"], a["after_endpoint"]), (3, 2))
        self.assertEqual((a["source_peak_after_start"], a["source_peak_after_endpoint"]), (0.5, 0.0))
        self.assertEqual(audit.window(wave, 10, 11)["after_start"], 0)
        with self.assertRaises(ValueError):
            audit.window(wave, 1, 1)
