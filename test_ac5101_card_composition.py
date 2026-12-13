import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac5101_card_composition as c


class CardComparison(unittest.TestCase):
    def test_same_picture_different_signal_and_vice_versa(self):
        keys = dict(a="abc", b="abd")
        for i in range(3):
            sides = [keys]*3
            sides[i] = dict(a="abc", b="axy")
            self.assertEqual(c.prefix_map(["a", "b"], *sides)["b"], (1, "a"))
        self.assertEqual(c.prefix_map(["a", "b"], keys, keys, keys)["b"], (2, "a"))
        self.assertEqual(c.prefix_map(["a", "b"], keys, dict(a="abc", b="xyz"), keys)["b"], (0, ""))

    def test_no_nested_cut_or_invalid_clock(self):
        keys = dict(a="abc", b="ab")
        for bad in ([keys]*3, [keys, keys, dict(a="a", b="ab")]):
            with self.assertRaises(ValueError):
                c.prefix_map(["a", "b"], *bad)
        with self.assertRaises(ValueError):
            c.prefix_map(["a", "a"], keys, keys, keys)

    def test_only_exact_trailing_silence(self):
        x = np.zeros((c.SPF+1, 2), "<f4")
        x[-1, 1] = 1e-24
        with self.assertRaises(ValueError):
            c.sound_prefix(x, 1)
        y, omitted = c.sound_prefix(x, 2)
        self.assertEqual((len(y), omitted), (2*c.SPF, 0))
        np.testing.assert_array_equal(y[:len(x)], x)
        x[-1, 1] = 0
        self.assertEqual(c.sound_prefix(x, 1)[1], 1)
        x[2, 0] = np.nan
        with self.assertRaises(ValueError):
            c.sound_prefix(x, 2)

    def test_overlay_difference_straddles_batch(self):
        primary = np.zeros((45, 2, 3, 3), np.uint8)
        alt = primary[:32].copy()
        alt[29, 0, 0] = 1
        alt[30, 1, 2] = 9
        d = c.sensitivity(primary, alt)
        self.assertEqual([d[k] for k in ("changed", "ge8", "peak", "pixels", "first", "last")],
                         [2, 1, 9, 2, [29], [30]])
        with self.assertRaises(ValueError):
            c.sensitivity(alt, primary)

    def test_index_lookup_uses_source_tick_not_output_tick(self):
        bank = dict(a=(np.arange(5), np.arange(5)+6))
        p = [("a", 4), ("a", 1), None]
        np.testing.assert_array_equal(c.take(p, bank, 0, 2, 1), [10, 7])
        for end in (0, 3, 4):
            with self.assertRaises(ValueError):
                c.take(p, bank, 0, end)

    def grid(self):
        routes, titles, cards = [], [], []
        for i in range(10):
            e, name = str(i), f"transform-{i}"
            titles.append(dict(event=name, title=name))
            cards.append(dict(event=e, request="1513", role="entry"))
            for req in range(1527+i%2, 1530):
                r = f"{i}/{req}"
                cards.append(dict(event=r, request=str(req), role="result"))
                for t in ([""] if req == 1527 else ["", name]):
                    routes.append(dict(row=len(routes), entry=e, result=r, transformation=t))
        return routes, titles, cards

    def test_full_grid_collapses_only_repeated_occurrences(self):
        groups = c.group_map(*self.grid())
        self.assertEqual(len(groups), 10)
        self.assertEqual(sum(len(g["results"]) for g in groups), 25)
        self.assertEqual([i for g in groups for i in g["rows"]], list(range(45)))

    def test_wrong_result_identity_signal_or_grid(self):
        for num, idx, key, value in [(0, 2, "transformation", ""), (0, 2, "transformation", "transform-9"),
                                      (0, 32, "row", "5"), (1, 0, "event", "transform-1"),
                                      (2, 1, "request", "1528"), (2, 15, "role", "wrong")]:
            rows = self.grid()
            rows[num][idx][key] = value
            with self.assertRaises(ValueError):
                c.group_map(*rows)
