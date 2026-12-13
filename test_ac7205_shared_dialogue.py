import unittest

from tools.frida_runtime_probe import audit_ac7205_shared_dialogue as audit


class SharedDialogueTests(unittest.TestCase):
    def test_group_by_recording_not_words(self):
        u = dict(unit="left", request="8312", samples=251718, sha256="same", bus="VOICE", start_sample=33600)
        v = dict(u, unit="right", start_sample=1600)
        self.assertEqual(audit.repeats([v, u, dict(u, bus="SE")]), [(u, v)])
        self.assertEqual(audit.repeats([u, dict(v, sha256="different")]), [])
        for other in (dict(v, start_sample=1599), dict(v, samples=8), dict(v, request="other"), u):
            with self.assertRaises(ValueError):
                audit.repeats([u, other])

    def test_shared_body_may_be_a_different_effect_mix(self):
        intro = dict(unit="a", bus="SE", request="10390", sha256="intro", start_sample=0, samples=122299)
        plain = dict(intro, unit="b", request="other", sha256="effect", samples=207387)
        shifted = dict(plain, unit="a", start_sample=32640, samples=207360)
        row, = audit.compare_se([plain, shifted, intro], "a", "b", 32000)
        self.assertEqual((row["after_align_samples"], row["length_delta_samples"],
                          row["intro_overlap_samples"]), (640, -27, 90299))
        for cues in ([plain, shifted], [plain, intro], [plain, intro, dict(shifted, sha256="other")]):
            with self.assertRaises(ValueError):
                audit.compare_se(cues, "a", "b", 32000)

    def test_path_mapping_requires_both_intro_and_body(self):
        order = ["h", audit.INTRO, "base", "expanded"]
        row = dict(row=5, retained="h|expanded", terminal_deferred=True)
        only, = audit.mapping([row], order, {"expanded": "base"})
        self.assertEqual(only["proposed_visual_units"].split("|"), order[:3])
        self.assertFalse(only["exact_audio_claim"])
        for invalid in (["h", "base", "expanded"], ["h", "base", audit.INTRO, "expanded"]):
            with self.assertRaises(ValueError):
                audit.mapping([row], invalid, {"expanded": "base"})
        with self.assertRaises(ValueError):
            audit.mapping([dict(row, retained="expanded|base")], order, {"expanded": "base"})

    def test_srt_ticks_on_30fps_grid(self):
        self.assertEqual(audit.frame_of("00:01:19,666"), 2390)
        self.assertEqual(audit.frame_of("00:02:05,247"), 3758)
        with self.assertRaises(ValueError):
            audit.frame_of("00:01:60,000")
