import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_button_continuity as model


class ContinuityTests(unittest.TestCase):
    def test_route_position_is_not_anthology_adjacency(self):
        routes = {7: [(0, "a"), (4, "q"), (6, "z")]}
        record = dict(row="7", selectors="[0, 4, 6]", events="a>q>z",
                      native_session_proven="False", bound_units="alias>button>z")
        b = dict(route=7, position=1, previous="a", button="q", selector=4, unit="button", next="z")
        model.route_edges(routes, [record], [b])
        for change in (dict(previous="alias"), dict(next="a"), dict(position=-1), dict(unit="q")):
            with self.assertRaises(ValueError):
                model.route_edges(routes, [record], [dict(b, **change)])
        with self.assertRaises(ValueError):
            model.route_edges(routes, [dict(record, selectors="[0, 6, 4]")], [b])

    def test_local_frame_restart_and_wrap(self):
        ticks = model.br.movie_clock([0, 79, 0, 79, 0, 79, -1], [0, 3, 1], 80, 30, 239)
        schedule = model.timeline([(30, 80, "LP"), (0, 30, "intro")], ticks, 80)
        h = model.hypotheses(schedule, 142, 96)
        self.assertEqual(h["CLEAR"], [None]*96)
        self.assertEqual(h["FREEZE"], [("LP", 11)]*96)
        self.assertEqual(h["ADVANCE"][0], ("LP", 12))
        self.assertEqual(h["ONE_TICK_LATE"][0], ("LP", 13))
        self.assertEqual(h["ADVANCE"][38], ("LP", 0))
        self.assertEqual(h["RESTART"][0], ("intro", 0))
        self.assertEqual(h["RESTART"][80], ("LP", 0))

    def test_projected_only_is_not_part_of_old_cut(self):
        schedule = model.timeline([(0, 270, "main"), (270, 300, "loop")], list(range(300)), 300)
        h = model.hypotheses(schedule, 240, 31)
        self.assertEqual(h["FREEZE"][0], ("main", 239))
        self.assertEqual(h["ADVANCE"][29:31], [("main", 269), ("loop", 0)])
        with self.assertRaises(ValueError):
            model.hypotheses(schedule, 240, 60)

    def test_event_clock_gaps_and_overlaps_are_not_filled(self):
        for bad in ([(1, 3, "a")], [(0, 2, "a"), (1, 3, "b")], [(0, 4, "a")]):
            with self.assertRaises(ValueError):
                model.timeline(bad, [0, 1, 2], 3)
        with self.assertRaises(ValueError):
            model.timeline([(0, 3, "a")], [0, None], 3)

    def test_pixel_locator_is_separate_from_exact_equality(self):
        a = np.zeros((19, 2, 3, 3), np.uint8)
        b = a.copy()
        b[1, 0, 0] = 1
        diff = model.discriminate((a, b))
        self.assertEqual(diff, dict(first_diff=1, differing_frames=1, pixels_16=0, best_tick=""))
        b[16, 0] = 255
        b[15, 1, 1] = 16
        self.assertEqual(model.discriminate((a, b)),
                         dict(first_diff=1, differing_frames=3, pixels_16=3, best_tick=16))
        with self.assertRaises(ValueError):
            model.discriminate((a, b[:5]))

    def test_occlusion_may_make_different_clocks_identical(self):
        empty = np.zeros((232, 416, 3), np.uint8)
        first = (("first", ()), 0)
        second = (("second", ()), 0)
        clock = dict(cut=1, schedule=[first, second, first])
        palette = {first: empty+20, second: empty+40}
        for opacity, count in ((255, 1), (0, 3)):
            pairs = []
            hashes = model.evaluate("p", "button", clock, [(empty, empty[..., 0]+opacity)], palette, pairs)
            self.assertEqual(len(set(hashes.values())), count)
            self.assertEqual(len(pairs), 7)
            self.assertEqual(pairs[-1]["differing_frames"], int(opacity == 0))

    def test_alias_is_conditional_even_if_source_fully_agrees(self):
        rows, clocks, renders = [], {}, {}
        for j in range(14):
            prev = str(j)
            record = dict(unit="ac4901_091@"+prev, representative="ac4901_091@0", frames="142",
                          predecessor=prev, parent_movie_index="11", parent_movie_sha="sha",
                          all_button_inputs="common", classification="MODEL_ALIAS" if j else "KEEP_STATE")
            rows.append(record)
            clocks[prev] = dict(cut=142, loop=30, length=80, schedule=[(("sha", ()), 11)]*142)
            renders[prev, "ac4901_091"] = {k: k for k in model.MODES}
        decisions = model.aliases(rows, clocks, renders)
        self.assertEqual(len(decisions), 13)
        self.assertFalse(any(x["merge_permitted"] for x in decisions))
        rows[1]["parent_movie_index"] = "12"
        with self.assertRaises(ValueError):
            model.aliases(rows, clocks, renders)


if __name__ == "__main__":
    unittest.main()
