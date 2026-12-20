import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_news_slot_edges as m


class TestNewsSlotEdges(unittest.TestCase):
    def test_selectors_not_inferred_from_sequence(self):
        rows = [dict(row="9", native="a|b", selectors="1|6")]
        events = [dict(event="a", selector_visits="199:9:1"), dict(event="b", selector_visits="199:9:6")]
        self.assertEqual(m.validate_visits(events, rows, 199), 2)
        with self.assertRaises(ValueError):
            m.validate_visits(events, rows+rows, 199)
        with self.assertRaises(ValueError):
            m.validate_visits(events, rows, 200)

    def test_one_clock_per_event_not_per_cue(self):
        cue = dict(event="x", cut=1, ms=0, grid=0, samples=2000)
        end, spans = m.placements(["x", "y"], [cue, dict(cue, ms=1), dict(cue, event="y")], "ms")
        self.assertEqual((end, [z["start"] for z in spans]), (3200, [0, 1, 1600]))
        with self.assertRaises(ValueError):
            m.placements(["x"], [cue, dict(cue, cut=2)], "grid")
        with self.assertRaises(ValueError):
            m.placements(["x", "missing"], [cue], "ms")

    def test_pair_count_not_triple_span_count(self):
        cue = dict(start=0, end=6, event="a", request="1", slot=3, raw="x")
        cues = [cue, dict(cue, start=1, request="2"), dict(cue, start=2, end=4, request="3", event="b", raw="z"),
                dict(cue, slot=None), dict(cue, slot=4), dict(cue, start=6, end=7, request="4")]
        def load(key):
            return np.full((6, 2), int(key == "x"))
        spans, count, cross = m.pressure(cues, load)
        self.assertEqual((count, cross), (3, 2))
        self.assertEqual([z["sources"] for z in spans], [2, 3, 2])
        self.assertEqual([z["jointly_nonzero"] for z in spans], [1, 0, 2])

    def test_trailing_samples_have_separate_energy_grade(self):
        audio = np.zeros((500, 2), "f")
        self.assertEqual(m.clocks.extent(audio, 20)["kind"], "ZERO")
        audio[-1] = 1e-8
        self.assertEqual(m.clocks.extent(audio, 20)["kind"], "NONZERO")
        self.assertEqual(m.clocks.extent(audio, 500)["kind"], "INSIDE")
        audio[20:] = 0.1
        self.assertEqual(m.clocks.extent(audio, 20)["kind"], "ACTIVE")
