import unittest

from tools.frida_runtime_probe import audit_native416_review_page_bindings as b


class PageBindings(unittest.TestCase):
    def setUp(self):
        self.lines = [dict(event="a", request=q, sample=1600, samples=4800) for q in ("a", "b")]

    def test_simultaneous_not_an_alias(self):
        self.assertIs(b.assign(self.lines, "a", "b", 1), self.lines[1])
        with self.assertRaises(ValueError):
            b.assign(self.lines, "a", "", 2)

    def test_continuation_inside_active_voice_only(self):
        self.assertIs(b.assign(self.lines[:1], "a", "", 3), self.lines[0])
        for event, time in (("x", 3), ("a", 1), ("a", 4)):
            with self.assertRaises(ValueError):
                b.assign(self.lines[:1], event, "", time)

    def test_guide_result_not_entry(self):
        seq = [dict(event="entry", result="result", start_frame=20, transition=40, end_frame_exclusive=80)]
        self.assertEqual(b.chapter(seq, "result", 42*1600), (40, 80))
        with self.assertRaises(ValueError):
            b.chapter(seq, "result", 26*1600)

    def test_truncated_zeros_not_whole_take(self):
        self.assertEqual(b.position(36, dict(global_frame="1", samples_used="1006400", samples="1078401")),
                         (1600, 1006400))
        with self.assertRaises(ValueError):
            b.position(41, dict(sample="90", stop="89"))
