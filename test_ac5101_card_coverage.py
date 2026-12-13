"""Deterministic card input coverage without game or installed packs."""
import json
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac5101_card_coverage as cov


def line_track():
    clock = list(range(360))
    host = dict(role="line", event="a", name="lines", frames="360", loop="240",
                opacity_end="13", flags="[0,3,1]", clock_sha256=cov.sha(cov.history.json_bytes(clock)))
    layer = dict(event="a", role="line", host="lines", nonzero_stop="13", renderer="7",
                 default_skip="False", opacity="1.0")
    return host, [dict(layer, first=0, end=240, identity="one", default_runs="[[0,13,0]]"),
                  dict(layer, first=240, end=360, identity="two", default_runs="[]")]


class CardCoverageTest(unittest.TestCase):
    def test_zero_opacity_not_a_loop_or_replacement(self):
        host, layers = line_track()
        track = cov.rebuild(host, layers, True)
        self.assertEqual(track[:13], [("one", t) for t in range(13)])
        self.assertEqual(track[13:], [None]*347)
        self.assertEqual(cov.coverage_end({"line": track}), 13)
        for runs in ([[0, 14, 0]], [[0, 13, 1]], [[0, 8, 0], [7, 13, 7]], [[0, 12, 0]], [[0, 13, -1]]):
            with self.assertRaises(ValueError):
                cov.rebuild(host, [dict(layers[0], default_runs=json.dumps(runs)), layers[1]], True)
        with self.assertRaises(ValueError):
            cov.rebuild(host, layers[:1], True)

    def test_missing_assignment_does_not_inherit_peer(self):
        host, layers = line_track()
        extra = dict(layers[0], identity="", default_skip="True", peer_not_substitute="one")
        with self.assertRaisesRegex(ValueError, "unbound"):
            cov.rebuild(host, [extra]+layers, True)
        extra["default_runs"] = "[]"
        self.assertEqual(cov.rebuild(host, [extra]+layers, True), cov.rebuild(host, layers, True))
        with self.assertRaises(ValueError):
            cov.rebuild(dict(host, clock_sha256="0"*64), layers, True)

    def test_luma_threshold_and_chroma_need_fully_open_cell(self):
        a = np.array([1, 255, 0, 250, 255, 9], np.uint8)
        b = np.array([9, 0, 1, 250, 0, 13], np.uint8)
        alpha = np.zeros(4, np.uint8)
        self.assertEqual(cov.witnesses(a, b, alpha, 2, 2), (3, 2, 1, 1))
        alpha[1] = 1
        self.assertEqual(cov.witnesses(a, b, alpha, 2, 2), (2, 1, 0, 0))
        alpha[:] = 255
        self.assertEqual(cov.witnesses(a, b, alpha, 2, 2), (0, 0, 0, 0))
        with self.assertRaises(ValueError):
            cov.witnesses(a, b, alpha, 3, 2)

    def test_ignore_clear_flash_but_not_renderer_state_or_content(self):
        bank = {"a": ["A"], "b": ["A"], "c": [None]}
        tracks = {"base": [("a", 0)], "flash": [("c", 0)]}
        self.assertEqual(cov.stack_keys(tracks, bank), cov.stack_keys({"base": [("b", 0)]}, bank))
        self.assertNotEqual(cov.stack_keys(tracks, bank), cov.stack_keys({"line": [("a", 0)]}, bank))
        with self.assertRaises(ValueError):
            cov.stack_keys({"flash": [("c", 0)]}, bank)

    def test_repeats_include_time_shifts_but_not_self(self):
        self.assertEqual(cov.compare("abcde", "xbcdy")["longest"], 3)
        self.assertEqual(cov.compare("abcde", "zabcx")["right_start"], 1)
        self.assertEqual(cov.compare("abcab", "abcab", True)["longest"], 2)
        self.assertEqual(cov.compare("abcde", "abcde", True)["longest"], 0)
        self.assertTrue(cov.compare("abc", "abc")["identical"])

    def test_nested_prefixes_not_pairwise_savings(self):
        models = {"a": "1234", "b": "1235", "c": "1246", "d": "8234"}
        groups = cov.shared_prefixes([dict(event=e, request="Y" if e == "c" else "X")
                                      for e in models], models)
        self.assertEqual([(x["first"], x["end"], x["members"], x["same_se"]) for x in groups],
                         [(0, 2, 3, False), (2, 3, 2, True)])
        self.assertEqual(sum(x["candidate_repeated_input_ticks"] for x in groups), 5)
        self.assertFalse(any(x["automatic_trim"] for x in groups))

    def test_prefix_is_not_a_loop_cut(self):
        self.assertEqual(cov.coverage_end({"a": [("a", 0), ("a", 1), ("a", 0)],
                                           "b": [("b", 0), None, ("b", 1)]}), 3)
        self.assertEqual(cov.coverage_end({"a": [("a", 0), ("a", 1), ("a", 0)]}), 2)


if __name__ == "__main__":
    unittest.main()
