import unittest

from tools.frida_runtime_probe import audit_native416_news_play_observations as audit


class NewsObservation(unittest.TestCase):
    def setUp(self):
        self.voice = dict(code_name="v", request_id="18")
        cb = dict(kind="forced_z2d_sound_callback", thread_id=2, player="P", forced_event_relative_ms=45,
                  callback=dict(function_name="reqSound", exec_frame=0, arg_count=1, args=[dict(value_string="v")]))
        self.items = [cb, dict(kind="forced_sound_code_lookup", request_id=18, code_name="v", thread_id=2,
                               forced_event_relative_ms=47),
                      dict(kind="forced_sound_play", code_name="v", thread_id=2, forced_event_relative_ms=52),
                      cb | dict(forced_event_relative_ms=1000)]

    def test_one_call_not_two(self):
        self.assertEqual(audit.verify_voice(self.items, self.voice), ([45, 1000], 47, 52))

    def test_repeat_call_or_wrong_window(self):
        for bad in (self.items+[self.items[2]], self.items[:-1],
                    self.items[:2]+[self.items[2] | dict(forced_event_relative_ms=1000)]+self.items[-1:],
                    self.items[:-1]+[self.items[-1] | dict(player="other")]):
            with self.assertRaises(ValueError):
                audit.verify_voice(bad, self.voice)

    def test_no_context_bleed(self):
        spec = dict(label="one", code="x")
        with self.assertRaisesRegex(ValueError, "different event"):
            audit.session([dict(forced_event_request_id=2, forced_event_label="two", forced_event_code="x")], spec, 2)

    def test_music_stays_excluded(self):
        off = dict(sound_id=551, request_id="226", volume_bus="BGM", disposition="EXCLUDE_VERIFIED_BGM")
        doc = dict(audio=[], strict_no_bgm_sound_bus_contract=dict(excluded_occurrences=[off]))
        self.assertEqual(audit.requests(doc), {"551": ("226", "BGM")})
        doc["audio"].append(dict(volume_bus="BGM", code_name="551"))
        with self.assertRaises(ValueError):
            audit.requests(doc)


if __name__ == "__main__":
    unittest.main()
