import unittest

from tools.frida_runtime_probe import audit_native416_ranch_voice_windows as audit


class WindowsTest(unittest.TestCase):
    def test_rounding(self):
        for frame, before, after in ((3376, 112534, 112533), (2812, 93734, 93733)):
            clock = [(before, before+2000)]
            self.assertEqual(audit.first(before), frame+1)
            self.assertEqual(audit.nearest_start(clock, 0, frame), after)
            self.assertEqual(audit.first(after), frame)
            self.assertEqual(clock[0][0], before)

    def test_keep_existing(self):
        for frame in range(90):
            for ms in (frame*1000//30, max(0, frame*1000//30-20)):
                self.assertEqual(audit.nearest_start([(ms, 5000)], 0, frame), ms)

    def test_reject_overlap_or_collapsed_page(self):
        for clock, page, frame in (([(0, 93734), (93734, 95841)], 1, 2812), ([(0, 100)], 0, 3)):
            with self.assertRaises(ValueError):
                audit.nearest_start(clock, page, frame)

    def test_unkeyed_cannot_supply_a_voice(self):
        z = dict(family="ac1102", event="ac1102_008", host="h", request="4034", sha256="x", clock="EVENT_LOCAL",
                 origin="LABEL_ONLY", status="NO_KEY", first="", role="primary", render_allowed="False")
        with self.assertRaisesRegex(ValueError, "unkeyed voice"):
            audit.keyed([z], [dict(z, families="ac1102", use_catalog_as_verbatim="False")],
                        [dict(unit=z["event"], request="4034", bus="VOICE")])
