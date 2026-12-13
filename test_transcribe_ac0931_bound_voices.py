from copy import deepcopy
import unittest

from tools.frida_runtime_probe import transcribe_ac0931_bound_voices as voice


class ListeningScope(unittest.TestCase):
    def setUp(self):
        self.src = [dict(request=k, event=v, frame="1", bus="VOICE", samples=48000)
                    for k, v in voice.EXPECTED.items()]

    def test_recording_not_other_requests(self):
        self.assertEqual(len(voice.selected(self.src+[dict(request="932")])), 2)
        for rows in [self.src[:1], self.src+self.src, [dict(x, bus="SE") for x in self.src],
                     [dict(x, frame="0") for x in self.src], [dict(x, event="wrong") for x in self.src]]:
            with self.assertRaises(ValueError):
                voice.selected(rows)

    def test_transcription_never_approves_or_changes_time(self):
        data = dict(sources=voice.selected(self.src), models={"model": {}})
        words = {k: [dict(start=0, end=1, probability=.4, word="a")] for k in voice.EXPECTED}
        doc = dict(inputs=data, status="LISTENING_DRAFT", approved=False, set_game_clock=False, words={"model": words})
        voice.validate(doc, data)
        for change in [dict(approved=True), dict(set_game_clock=True), dict(words={})]:
            with self.assertRaises(ValueError):
                voice.validate(doc | change, data)
        bad = deepcopy(doc)
        bad["words"]["model"]["8354"][0]["end"] = 1.1
        with self.assertRaises(ValueError):
            voice.validate(bad, data)
