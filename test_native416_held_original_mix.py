import unittest

from tools.frida_runtime_probe import audit_native416_held_original_mix as held


class OriginalMix(unittest.TestCase):
    def setUp(self):
        self.ch = dict(event="ac1104_017", start_frame=20, end_frame_exclusive=350)
        self.c = dict(unit="ac1104_017", start_sample=302*1600, destination_sample=322*1600,
                      samples=41931, original_ms=10067, bus="VOICE", basis="parent_frame")

    def test_exact_parent_not_rounded_ms(self):
        self.assertEqual(held.placement(self.c, self.ch), 28*1600)
        for kwargs in (dict(original_ms=10068), dict(basis="event_ms"), dict(basis="child_frame"),
                       dict(samples=44801), dict(destination_sample=302*1600)):
            with self.assertRaises(ValueError):
                held.placement(dict(self.c, **kwargs), self.ch)

    def test_runtime_is_event_specific(self):
        c = dict(self.c, start_sample=96, destination_sample=32096, original_ms=2, basis="runtime_ms")
        with self.assertRaises(ValueError):
            held.placement(c, self.ch)
        self.assertEqual(held.placement(dict(c, unit="ac1103_013"), dict(self.ch, event="ac1103_013")), 527904)

    def test_missing_source_not_generalized(self):
        c = dict(self.c, sha256=held.EXTRA, request="6214", sound_id=15435, granule=41931)
        with self.assertRaisesRegex(ValueError, "extra source"):
            held.recording(c, {}, None, {})

    def test_unrelated_or_approved_reference_rejected(self):
        with self.assertRaises(ValueError):
            held.edition_files({}, "1", {}, [], {}, "x")
        row = dict(group="2", sha256="x", edition="none", path="test", status="HOLD",
                   family="ac1103", approved="True", upload="False")
        with self.assertRaisesRegex(ValueError, "decision drift"):
            held.edition_files({}, "2", dict(family="ac1103"), [row], {"x": row}, "x")


if __name__ == "__main__":
    unittest.main()
