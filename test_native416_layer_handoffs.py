import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_layer_handoffs as h


class HandoffTests(unittest.TestCase):
    def test_original_selectors_not_bound_aliases(self):
        record = dict(events="a>b", selectors="[0, 4]", bound_units="alias>b",
                      native_session_proven="False")
        codes = [7, 0, 0, 0, 29]
        self.assertEqual(h.verify_path(record, codes, {0: "a", 4: "b"}), [(0, "a"), (4, "b")])
        for delta in (dict(selectors="[0, 1]"), dict(events="alias>b"), dict(native_session_proven="True")):
            with self.assertRaises(ValueError):
                h.verify_path(dict(record, **delta), codes, {0: "a", 4: "b"})

    def test_only_untouched_movie_can_survive(self):
        path = [(0, "both"), (3, "shutter"), (8, "ac0915_001")]
        movies = {"both": {5, 11}, "shutter": {11}, "ac0915_001": {5}}
        touched = dict(movies, shutter={11, 35, 36})
        first, second = h.replay(path, touched, movies)
        self.assertEqual((first["previous"], first["prior_layer"]), ("both", 5))
        self.assertEqual(h.classify(first, {11}, 2), h.SHUTTER)
        self.assertEqual((second["previous"], second["prior_layer"]), ("shutter", 11))
        self.assertEqual(h.classify(second, {5}, 2), h.RETURN)
        self.assertFalse(list(h.replay(path[1:2], touched, movies)))

    def test_empty_definition_ends_carry(self):
        path = [(0, "src"), (1, "button")]
        movies = {"src": {5}, "button": {47}}
        edge, = h.replay(path, movies, movies)
        self.assertEqual(h.classify(edge, {47}, 1), h.BUTTON)
        self.assertFalse(list(h.replay(path, dict(movies, button={5, 47}), movies)))
        with self.assertRaises(ValueError):
            list(h.replay(path, dict(movies, button={5}), movies))

    def test_unknown_and_nonterminal_wrap_do_not_pass(self):
        edge = dict(event="ac0915_001", selector=8, position=2, prior_layer=11)
        for change in (dict(event="other"), dict(selector=3), dict(position=1), dict(prior_layer=5)):
            with self.assertRaises(ValueError):
                h.classify(dict(edge, **change), {5}, 2)

    def test_missing_layer_in_two_successive_cells(self):
        path = [(0, "a"), (1, "b"), (3, "b")]
        movies = {"a": {5}, "b": {47}}
        self.assertEqual([(x["prior_position"], x["position"]) for x in h.replay(path, movies, movies)],
                         [(0, 1), (0, 2)])

    def test_partial_pixels_and_hidden_plate(self):
        top = np.array([[0, 0], [255, 254], [255, 255], [254, 255]], np.uint8)[:, None]
        base = np.full((4, 1, 2), 255, np.uint8)
        self.assertEqual(h.coverage(top, base, 2), ([(0, 2), (1, 1)], [0]))
        base[1, 0, 0] = 250
        self.assertEqual(h.coverage(top, base, 2), ([(0, 2), (1, 1), (3, 1)], [0]))
        base[-1, 0, 1] = 0
        with self.assertRaises(ValueError):
            h.coverage(top, base, 2)

    def test_reject_different_viewports_or_duration(self):
        top = np.zeros((30, 3, 3), np.uint8)
        base = np.full((480, 3, 3), 255, np.uint8)
        for bad in (base[:, :2], base[:11], base.astype(float)):
            with self.assertRaises(ValueError):
                h.coverage(top, bad, 18)
