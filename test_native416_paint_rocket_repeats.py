import unittest

from tools.frida_runtime_probe import audit_native416_paint_rocket_repeats as audit


class FrameAudit(unittest.TestCase):
    def test_following_chapter_is_not_part_of_the_match(self):
        runs = audit.ranges(list("ABCDABCD"), list("aabcccdd"))
        self.assertEqual([(r["left"], r["right"], r["length"]) for r in runs],
                         [(0, 4, 2), (2, 6, 1), (3, 7, 1)])
        self.assertEqual({r["uninterrupted"] for r in runs}, {4})

    def test_overlapping_freezes_do_not_inflate_counts(self):
        keys = [("still", "silent", "")]*17
        frames, repeated = audit.classify(8, keys, ["one"]*17, [("x", 1, True)]*17, [True]*17)
        self.assertEqual(len(repeated), 16)
        self.assertTrue(all(z["first"] == 0 for z in frames))
        self.assertTrue(all(not z["across"] and not z["auto_cut"] for z in repeated))

    def test_keeps_new_voice_and_new_word(self):
        a = ("same", "alice", "hello")
        self.assertEqual(audit.unique_map([a, ("same", "other", "hello"), ("same", "alice", "bye"), a]),
                         [0, 1, 2, 0])

    def test_same_selector_is_not_counted_twice(self):
        e = dict(family="ac7206", event="a", selector_visits="200:0:1|200:0:1")
        with self.assertRaisesRegex(ValueError, "selector collision"):
            audit.routes([e], [], {})
