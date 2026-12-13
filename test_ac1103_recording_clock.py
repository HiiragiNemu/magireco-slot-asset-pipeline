import struct
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac1103_recording_clock as clock


class RecordingTimeTests(unittest.TestCase):
    def test_integer_conversion_large_origin(self):
        base = 170871369880
        packet = clock.MAGIC+struct.pack("<Iqqq", 3, base, base+16667, base+33333)
        stamps, residual = clock.correlate(packet, np.array([0, 1500, 3000]))
        self.assertEqual(stamps[0], base)
        self.assertEqual(residual.tolist(), [0, 3, -3])

    def test_bad_length_signature_order_or_clock(self):
        packet = clock.MAGIC+struct.pack("<Iqq", 2, 10, 10010)
        for blob, ticks in [(packet[:-1], [0, 900]), (packet+b"x", [0, 900]), (packet, [0, 0]),
                            (b"X"+packet[1:], [0, 900]), (packet, [1, 901]), (packet, [0, 950]),
                            (clock.MAGIC+struct.pack("<Iqq", 2, 20, 20), [0, 900])]:
            with self.subTest(ticks=ticks), self.assertRaises(ValueError):
                clock.correlate(blob, np.array(ticks))

    @staticmethod
    def rows():
        return [dict(event="test", request=k, bus=bus, observed_play_ms=m,
                     host_load_ms=20, first_callback_ms=30, local_edit_sample=s,
                     delta_samples=m*48-s, apply_shift="False")
                for k, bus, m, s in [("se", "SE", 10, 0), ("v1", "VOICE", 40, 960), ("v2", "VOICE", 52, 1696)]]

    def test_common_unknown_offset_cancels(self):
        rows = self.rows()
        a, b = clock.relative_calls(rows, ["se"])
        self.assertFalse(a["apply_shift"])
        self.assertEqual(b["difference_samples"]-a["difference_samples"], -160)
        for row in rows:
            row["observed_play_ms"] += 137
            row["delta_samples"] += 137*48
        self.assertEqual(clock.relative_calls(rows, ["se"])[0]["difference_samples"], a["difference_samples"])

    def test_missing_duplicate_reference_and_music(self):
        for key, value in [("bus", "BGM"), ("request", "se"), ("apply_shift", "True"), ("event", "other"),
                           ("delta_samples", 0), ("host_load_ms", 41)]:
            rows = self.rows()
            rows[1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                clock.relative_calls(rows, ["se"])
        for names in [["x"], ["se", "se"], ["v1"]]:
            with self.assertRaises(ValueError):
                clock.relative_calls(self.rows(), names)
