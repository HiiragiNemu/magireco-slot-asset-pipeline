import json
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_challenge_transition as transition


class ChallengeTransitionTests(unittest.TestCase):
    def setUp(self):
        self.a = dict(time=158, value=1, curve_type=1)
        self.b = dict(time=159, value=0, curve_type=1)
        self.fade = dict(parameter_id=19, value_type=2, reference_flag=0, load_flags=[0, 0, 0],
                         key_count=2, keys=[self.a, self.b])
        self.steady = dict(self.fade, key_count=0, keys=[], static_value=1)

    def test_pre_first_fraction_terminal_and_after_last(self):
        self.assertEqual([transition.opacity(self.fade, t) for t in (114, 158, 158.5, 159, 176)],
                         [1, 1, 0.5, 0, 0])
        self.assertEqual(transition.opacity(self.steady, 159), 1)

    def test_unsupported_references_wraps_and_keys_fail_closed(self):
        for change in (dict(load_flags=[0, 1, 0]), dict(load_flags=[0, 0, 1]), dict(reference_flag=1),
                       dict(parameter_id=18), dict(value_type=1), dict(keys=[self.a, self.a]),
                       dict(keys=[self.b, self.a]), dict(keys=[self.a, dict(self.b, curve_type=2)]),
                       dict(keys=[self.a, dict(self.b, value=2)]), dict(key_count=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                transition.opacity(dict(self.fade, **change), 159)
        with self.assertRaises(ValueError):
            transition.opacity(self.fade, -1)
        with self.assertRaises(ValueError):
            transition.opacity(dict(self.steady, static_value=0), 159)

    @staticmethod
    def host(start, end, persist):
        return dict(fields=json.dumps([start, end]*3+[-1]), flags=json.dumps([0, 2, persist]),
                    frames=str(end-start+1), cut_frames="262", start=str(start), loop="0",
                    status="STRUCTURAL_KEY", cut_offset="0")

    def test_two_clocks_overlap_but_previous_opacity_is_zero(self):
        old = dict(transition.sequence(self.host(114, 176, 0), {}))
        new = dict(transition.sequence(self.host(159, 332, 1), {}))
        self.assertEqual(list(old.items()), list(enumerate(range(63), 114)))
        self.assertEqual(list(new.items()), list(enumerate(range(103), 159)))
        overlap = sorted(old.keys() & new.keys())
        self.assertEqual([old[t] for t in overlap], list(range(45, 63)))
        self.assertEqual([new[t] for t in overlap], list(range(18)))
        for t in overlap:
            self.assertEqual(transition.opacity(self.fade, t), 0)
            self.assertEqual(transition.opacity(self.steady, t), 1)

    def test_changed_parent_requires_new_proof(self):
        for change in (dict(loop="1"), dict(cut_offset="1"), dict(status="UNBOUND")):
            with self.assertRaises(ValueError):
                transition.sequence(dict(self.host(159, 332, 1), **change), {})

    def test_near_matches_are_never_aliases_or_source_substitutions(self):
        ref = np.arange(61)[:, None]*16
        intro = np.arange(103)[:, None]*16
        full = np.concatenate((intro, intro[13:84]+1))
        movie = {"main:3037": (None, None, ref[(np.arange(201)+40) % 60]+1),
                 "main:3038": (None, None, ref), "main:3036": (None, None, full, full)}
        result = transition.similarity(movie)
        self.assertEqual([(x["nearest"], x["offset"], x["candidates"]) for x in result],
                         [(201, 40, 121), (71, 13, 33)])
        self.assertTrue(all(not x["exact"] and not x["substitute"] and x["best"] > 0 for x in result))
        movie["main:3037"] = (None, None, ref[(np.arange(201)+41) % 60]+1)
        with self.assertRaises(ValueError):
            transition.similarity(movie)


if __name__ == "__main__":
    unittest.main()
