import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac2202_caption_trial as audit


class ListeningGridTest(unittest.TestCase):
    def test_check_partial_tail(self):
        audio = np.zeros((3201, 2))
        audio[0:1600] = 0.3
        self.assertEqual(audit.energies(audio), (1, []))
        audio[-1] = 1
        self.assertEqual(audit.energies(audio)[0], 3)
        with self.assertRaises(ValueError):
            audit.energies(np.zeros((1600, 2)))

    def test_parent_grid_and_caption_edge(self):
        voice = dict(request="8056", role="VOICE", start="48000", global_start="64000",
                     global_end="192000", samples="128000", event="demo", sha256="hash")
        chapter = dict(voice="8056", first="10", end_sample="192000", event="demo")
        row = dict(event="demo", request="8056", pages=[dict(first=0, end=80, ja="声", zh="声音")])
        signal = np.full((128000, 2), 0.2)
        page, = audit.cue_grid(row, voice, chapter, signal)
        self.assertEqual((40, 120, "黑江：声音"), (page["first"], page["end"], page["zh"]))
        for bad in [dict(start=0), dict(role="SE"), dict(global_start=64001), dict(request="8057")]:
            with self.assertRaises(ValueError):
                audit.cue_grid(row, voice | bad, chapter, signal)
        row["pages"][0]["end"] = 79
        with self.assertRaises(ValueError):
            audit.cue_grid(row, voice, chapter, signal)
