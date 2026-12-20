import unittest

from tools.frida_runtime_probe import audit_native416_review_burn_coverage as b


class BurnsTest(unittest.TestCase):
    def test_fractional_tail(self):
        page = dict(first="1", end="3", page="2", ordinal="3")
        win = dict(first_sample="0", stop_sample="1601", ordinal="2")
        self.assertEqual(b.absent(win, [page]), "2")
        self.assertEqual(b.absent(dict(win, stop_sample="1600"), [page]), "")
        with self.assertRaises(ValueError):
            b.absent(dict(win, ordinal="3"), [page])

    def test_second_voice_must_not_be_dropped(self):
        pages = [dict(first="0", end="2", page=k) for k in ("3", "4")]
        span = dict(first="0", end="2", frames="2", pages="3|4", max_residual="0", min_seen="9")
        b.check_spans(pages, [span], 2)
        with self.assertRaises(ValueError):
            b.check_spans(pages, [dict(span, pages="3")], 2)

    def test_missing_blank_region(self):
        page = dict(first="0", end="1", page="1")
        with self.assertRaises(ValueError):
            b.check_spans([page], [], 2)
