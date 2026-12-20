import unittest

from tools.frida_runtime_probe import audit_ac5102_prompt_variants as p


def voice(request, start, end):
    return dict(bus="VOICE", origin="primary", host_sha256="host", request=request, sha256="wave",
                start_sample=str(start), end_sample=str(end))


class PromptTests(unittest.TestCase):
    def test_intervals_are_half_open_and_se_is_not_voice(self):
        prompt = voice("prompt", 10, 20)
        sounds = [dict(voice("se", 0, 20), bus="SE"), voice("a", 0, 10), prompt]
        self.assertFalse(p.intersections("a", sounds, prompt))
        sounds.append(voice("b", 9, 19))
        self.assertEqual([(r["scope"], r["intersection_samples"]) for r in p.intersections("a", sounds, prompt)],
                         [("NON_PROMPT", 1), ("WITH_PROMPT", 9)])

    def test_common_wav_does_not_erase_five_frames(self):
        a, b = voice("6857", 24000, 133980), voice("6857", 32000, 141980)
        self.assertNotEqual(p.body_clock([a]), p.body_clock([b]))
        self.assertEqual(p.body_clock([a, b]), p.body_clock([b, a]))
        self.assertNotEqual(p.body_clock([a, a]), p.body_clock([a]))

    def test_button_audio_must_share_its_own_key_not_the_event_origin(self):
        row = dict(event="a", base_signature="base", frames="260")
        btn = "ac8002_chance_btn_osite"
        layers = [dict(event="a", slot="47", width="512", host=btn, host_start="176", host_loop="36",
                       host_frames="84", first=first, end=end, source=source)
                  for first, end, source in ((176, 212, "patch:1736"), (212, 260, "patch:1737"))]
        cue = dict(voice("7014", 281600, 310788), event="a", parent_frame="176", host="cap5102_hom_oshite_001")
        se = dict(cue, bus="SE", request="451", host=btn)
        result, bound = p.identify(row, layers, [cue, se])
        self.assertIs(bound, cue)
        self.assertEqual((result["frame"], result["speaker_code"], result["first_cycle_excess"]), (176, "hom", 0))
        for bad in (dict(se, request="1475"), dict(se, parent_frame="0"), dict(se, start_sample="0")):
            with self.assertRaises(ValueError):
                p.identify(row, layers, [cue, bad])
        with self.assertRaises(ValueError):
            p.identify(row, layers[::-1], [cue, se])
        with self.assertRaises(ValueError):
            p.identify(row, layers, [se])
