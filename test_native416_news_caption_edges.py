import unittest

from tools.frida_runtime_probe import audit_native416_news_caption_edges as audit


class NewsCaptionEdges(unittest.TestCase):
    def test_long_read_does_not_override_full_voice(self):
        self.assertEqual(audit.window(1, 31, 103067, 135), 66)
        self.assertEqual(audit.window(21, 51, 103067, 155), 86)
        self.assertEqual(audit.window(21, 186, 251718, 186), 186)

    def test_no_rounding_down_or_truncation(self):
        self.assertEqual(audit.window(1, 11, 16001, 12), 12)
        for args in ((1, 11, 16001, 11), (0, 0, 1600, 1), (0, 2, 0, 2)):
            with self.assertRaises(ValueError):
                audit.window(*args)

    def test_same_recording_is_not_text_identity(self):
        base = dict(event="a", request="v", first=21, end=102, trial_end=101, voice_sha256="w",
                    voice_samples=110000, ja_sha256="x", zh_sha256="y")
        direct = dict(base, event="b", first=1, end=81, trial_end=81)
        pairs = [dict(prefixed="a", direct="b", voice="v")]
        match, = audit.align([base, direct], [], {}, pairs)
        self.assertEqual(match["old_delta"], 1)
        self.assertFalse(match["drop_allowed"])
        with self.assertRaises(ValueError):
            audit.align([base, dict(direct, zh_sha256="changed")], [], {}, pairs)


if __name__ == "__main__":
    unittest.main()
