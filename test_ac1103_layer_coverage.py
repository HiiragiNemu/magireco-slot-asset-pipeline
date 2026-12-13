import unittest
import numpy as np

from tools.frida_runtime_probe import audit_ac1103_layer_coverage as audit


class UncompositedFramesTests(unittest.TestCase):
    def test_underlying_variant_must_match_including_chroma_and_alpha(self):
        source = [("base", "main:2553", 23, ("color", "alpha")), ("title", "main:2562", 23, ("a", "b"))]
        other = [("base", "main:2552", 23, ("color", "alpha")), source[1]]
        audit.match_layers(source, other)
        for replacement in [("base", "main:2552", 23, ("other", "alpha")),
                            ("base", "main:2552", 23, ("color", "other")),
                            ("base", "main:2552", 24, ("color", "alpha")),
                            ("base", "main:9999", 23, ("color", "alpha")),
                            ("moved", "main:2552", 23, ("color", "alpha"))]:
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                audit.match_layers(source, [replacement, other[1]])
        with self.assertRaises(ValueError):
            audit.match_layers(source, other[::-1])
        with self.assertRaises(ValueError):
            audit.match_layers(source, other[:1])

    def test_first_different_sound_and_last_different_picture(self):
        a, b = "ac1103_001", "ac1103_009"
        spans = {a: dict(source_first=0, source_end_exclusive=91, start_frame=0),
                 b: dict(source_first=30, source_end_exclusive=210, start_frame=91)}
        for event, time, expected in [(b, 29, (a, 29)), (a, 30, (a, 30)), (b, 30, (b, 91)),
                                      (a, 90, (a, 90)), (a, 91, (b, 152)), (b, 209, (b, 270))]:
            self.assertEqual(audit.resolve(event, time, spans), expected)
        with self.assertRaises(ValueError):
            audit.resolve(a, 210, spans)

    def test_any_channel_and_one_nonzero_sample_prevent_silent_tail(self):
        wave = np.zeros((16, 2), "f")
        self.assertEqual(audit.last_signal(wave, 14), 0)
        wave[12, 1] = 1e-30
        self.assertEqual(audit.last_signal(wave, 14), 13)
        wave[15, 0] = -1e-9
        with self.assertRaises(ValueError):
            audit.last_signal(wave, 14)
        wave[15, 0] = np.nan
        with self.assertRaises(ValueError):
            audit.last_signal(wave, 16)

    def test_bad_container_rejected_before_decode(self):
        row = dict(frames=10, width=416, height=232, raw_sha256=audit.sha(b"original"))
        with self.assertRaisesRegex(ValueError, "source bytes"):
            audit.plane_keys(b"incomplete", row)
