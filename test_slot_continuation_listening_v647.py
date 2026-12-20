import unittest

from tools.frida_runtime_probe import slot_continuation_listening_v647 as t


class Listening(unittest.TestCase):
    def test_exact_early_end_is_not_a_new_trigger(self):
        v = dict(start=1600, end=4801)
        self.assertIs(t.covering([v, dict(start=6400, end=7000)], 3, 4), v)
        self.assertEqual(t.timing(3, 4, 1600, 3201), (2, 3201))

    def test_ambiguity_within_page(self):
        for other in (dict(start=3000, end=6000), dict(start=9500, end=10000)):
            with self.assertRaises(ValueError):
                t.covering([dict(start=100, end=20000), other], 3, 6)

    def test_boundary_start_and_end(self):
        for a,b in [(0,4800), (4800,7900)]:
            with self.assertRaises(ValueError):
                t.covering([dict(start=a, end=b)], 3, 4)

    def test_one_recording_two_page_clocks(self):
        self.assertEqual(t.timing(265,310,165*1600,232948)[0],100)
        self.assertEqual(t.timing(289,334,186*1600,232948)[0],103)

    def test_no_negative_clipping(self):
        for invalid in [(2,4,3201,9000),(3,3,1600,5000),(3,4,1600,3200),(3,4,6400,8000)]:
            with self.assertRaises(ValueError):
                t.timing(*invalid)

    def test_dont_take_a_label_or_guess_a_page(self):
        x = dict(text="大家", origin="EXACT", glyph_text="True", needs_wording_evidence="False")
        with self.assertRaises(ValueError):
            t.page_text("3046", 1, x)
        x["text"]="みんなも気を付けて"
        self.assertEqual(t.page_text("3046", 1, x)[1],"大家也都小心点。")
        with self.assertRaises(ValueError):
            t.page_text("3046", 1, dict(x, origin="LABEL_ONLY"))

    def test_text_count_and_three_pages(self):
        self.assertEqual(len(t.WORDS),17)
        self.assertEqual(sum(len(x[1]) for x in t.WORDS.values()),35)
        self.assertEqual([r for r,x in t.WORDS.items() if len(x[1])==3],["9069"])

    def test_avoid_alias_collision(self):
        x = {"event":"a", "host":"text"}
        with self.assertRaises(ValueError):
            t.unique([x,x], "event","host")
        self.assertEqual(len(t.unique([x,dict(x,event="b")],"event","host")),2)
