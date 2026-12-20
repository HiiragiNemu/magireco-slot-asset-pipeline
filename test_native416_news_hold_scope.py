import json
import unittest

from tools.frida_runtime_probe import audit_native416_news_hold_scope as h


class NewsHolds(unittest.TestCase):
    def make(self, start=0, mode=3, flag=1):
        parent = dict(event="e", host="a", frames=3, start=start, loop=int(mode == 3), status="STRUCTURAL_KEY",
                      fields=json.dumps([start, start+2]*3+[-1]), flags=json.dumps([0, mode, flag]), layers=1)
        layer = dict(event="e", host="a", identity="one", first=start, end=start+3)
        return h.schedules(parent, [layer], {"one": ["a", "b", "c"]})

    def test_prefixed_gap(self):
        track = self.make(1)
        self.assertIsNone(h.tick(track, 0))
        self.assertEqual(h.tick(track, 4), ("one", 1, "b", "REPEAT"))
        with self.assertRaises(ValueError):
            h.sample([track], 0)

    def test_finite_lead_not_mode_one(self):
        self.assertEqual(h.tick(self.make(mode=1), 4)[1:], (2, "c", "HOLD"))
        self.assertIsNone(h.tick(self.make(mode=2, flag=0), 4))
        with self.assertRaises(ValueError):
            self.make(mode=2)
        with self.assertRaises(ValueError):
            h.sample([self.make(), self.make()], 2)

    def test_cut_is_exclusive(self):
        def at(i):
            return h.classify(i, 100, 1, True, True, True, "REPEAT")
        self.assertEqual(at(0), "NO_BASE_KEY")
        self.assertEqual(at(99), "SKIPPED_REPEAT")
        self.assertEqual(at(100), "OUTSIDE_PARENT")
        self.assertEqual(h.classify(64, 100, 0, True, True, True, "PASS"), "SKIPPED_INTERVAL")
        self.assertEqual(h.classify(2, 100, 1, False, False, True, "PASS"), "ENTRY_OFFSET")
        with self.assertRaises(ValueError):
            h.classify(50, 100, 0, True, True, True, "HOLD")


if __name__ == "__main__":
    unittest.main()
