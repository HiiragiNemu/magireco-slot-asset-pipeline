import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac4901_editorial_map as audit


class LocalEditTests(unittest.TestCase):
    def setUp(self):
        self.units = [dict(unit=u, event=u, old_start=lo, old_end=lo+4, start_frame=i*4,
                           end_frame_exclusive=i*4+4) for i, (u, lo) in enumerate([("a", 8), ("b", 0), ("c", 4)])]
        self.seq = {"a": list("abcd"), "b": list("ebcd"), "c": list("xycd")}
        self.sound = np.zeros((12*audit.SPF, 2), dtype="<f4")
        self.limit = dict(a=1, b=1, c=2)

    def test_flatten_split_aliases_at_the_frame_level(self):
        keep, aliases, proof = audit.trim(self.units, self.seq, self.limit, self.sound)
        self.assertEqual(keep, dict(a=1, b=2, c=4))
        self.assertEqual(aliases[-1]["witnesses"], ["b", "c"])
        self.assertEqual([(x["local"], x["witness"]) for x in proof if x["unit"] == "a"],
                         [(1, "b"), (2, "c"), (3, "c")])
        self.assertTrue(all(x["peer_local"] < keep[x["witness"]] for x in proof))

    def test_check_pcm_in_original_not_reordered_coordinates(self):
        self.sound[9*audit.SPF, 0] = .1
        with self.assertRaises(ValueError):
            audit.trim(self.units, self.seq, self.limit, self.sound)
        self.sound.fill(0)
        self.sound[7*audit.SPF, 1] = .1
        with self.assertRaises(ValueError):
            audit.trim(self.units, self.seq, self.limit, self.sound)

    def test_both_sides_need_silent_scheduled_intervals(self):
        self.limit.update(c=4)
        keep, aliases, proof = audit.trim(self.units, self.seq, self.limit, self.sound)
        self.assertEqual(keep, dict(a=1, b=4, c=4))
        self.assertEqual({q["witness"] for q in proof}, {"b"})
        self.assertEqual(len(aliases), 1)

    def test_occlusion_is_not_blanket_layer_drop(self):
        rect = audit.bg.CROP
        stacks = {"a": [[(7, 0, 1, rect), (2417, t, 1, rect)] for t in [4, 5]]}
        recipes = {"a": [("base", "overlay")]*2}
        self.assertEqual(audit.visible(stacks, recipes, {5})["a"], [("base", "overlay"), ("overlay",)])
        stacks["a"][1][-1] = (2417, 5, 3, rect)
        with self.assertRaises(ValueError):
            audit.visible(stacks, recipes, {5})

    def test_earlier_caption_requires_the_earlier_voice_and_node(self):
        cuts = [dict(unit="a", start_frame=100)]
        cues = [dict(unit="a", start=129*1600, end=145*1600, request=2740, bus="VOICE", source="x")]
        text = [dict(unit="a", event="a", start=129, end=159, request=2740, recording="x")]
        node = dict(node="cap", event_global_start_frame=29, event_global_end_frame_inclusive=58)
        scene = {"a": {"non_movie_text_z2d_nodes": [node]}}
        audit.caption_grid(cuts, cues, text, scene)
        cues[0]["start"] += 1600
        with self.assertRaises(ValueError):
            audit.caption_grid(cuts, cues, text, scene)
        text[0]["start"] += 1
        with self.assertRaises(ValueError):
            audit.caption_grid(cuts, cues, text, scene)


if __name__ == "__main__":
    unittest.main()
