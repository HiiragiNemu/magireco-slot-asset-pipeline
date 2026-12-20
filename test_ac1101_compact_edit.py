import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac1101_compact_edit as audit


class CatEdit(unittest.TestCase):
    def setUp(self):
        names = ("001", "008", "009", "010", "011", "002", "007", "003", "004", "005", "006", "012", "013")
        edges = [0, 210, 384, 594, 768, 873, 975, 1116, 1366, 1558, 1678, 1939, 2293, 2851]
        self.chapters = [dict(event="ac1101_"+s, start_frame=a, end_frame_exclusive=b)
                         for s, a, b in zip(names, edges, edges[1:])]
        self.frames = [dict(rgb="a", pcm="b", text="c", pages="0") for _ in range(2851)]

    def test_map_both_colours_and_retain_one_silent_still(self):
        pieces, kept, omitted = audit.mapping(self.chapters, self.frames)
        self.assertEqual(len(kept), 2588)
        self.assertEqual(len(omitted), 263)
        self.assertIn(1524, kept)
        self.assertNotIn(1525, kept)
        self.assertEqual(kept[77], 384)
        self.assertEqual(kept[287], 210)
        self.assertEqual(pieces["ac1101_010"]["out"], 364)
        self.assertEqual({k["output"] for k in omitted if k["frame"] >= 1525}, {1294})

    def test_one_different_caption_or_sample_prevents_collapse(self):
        for i, key in [(77, "text"), (287, "rgb"), (1557, "pcm")]:
            self.frames[i][key] = "not same"
            with self.assertRaisesRegex(ValueError, "alias requires"):
                audit.mapping(self.chapters, self.frames)
            self.frames[i][key] = {"rgb": "a", "text": "c", "pcm": "b"}[key]

    def test_never_cut_voice(self):
        pieces = {"ac1101_001": dict(event="ac1101_001", first=0, keep_end=77)}
        cue = dict(bus="VOICE", start=123199, end=123201, event="ac1101_001")
        with self.assertRaisesRegex(ValueError, "voice cut"):
            audit.compact_mix(pieces, np.zeros((78*1600, 2), "f4"), [cue])

    def test_route_order_is_per_branch(self):
        pieces = {"x": dict(out=55), "y": dict(out=10)}
        with self.assertRaisesRegex(ValueError, "reversed"):
            audit.check_order([dict(events="x|y", route=1)], pieces)
