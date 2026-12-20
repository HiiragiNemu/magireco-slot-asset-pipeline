import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_review_handoffs as audit


class WatchHandoffs(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(42)
        self.old = rng.random((36000, 2), dtype=np.float32)-.5
        self.new = rng.random((24000, 2), dtype=np.float32)-.5
        self.stems = [(20, 12000, self.new), (10, 0, self.old)]

    def test_tail_present_vs_cut_at_boundary(self):
        mix = self.old.copy()*.4
        mix[12000:] += self.new*.35
        fit = audit.diagnostic(self.stems, 10, mix, 12000)
        self.assertTrue(fit["retained"])
        self.assertEqual(fit["negative_gain"], 0)
        mix[12000:] = self.new*.35
        self.assertFalse(audit.diagnostic(self.stems, 10, mix, 12000)["retained"])

    def test_incomplete_windows_or_ambiguous_stems_fail(self):
        for stems, due in ((self.stems, 7199), (self.stems, 12001), (self.stems[:1], 12000),
                           (self.stems*2, 12000), (self.stems+[(30, -1, self.new)], 12000)):
            with self.assertRaises(ValueError):
                audit.diagnostic(stems, 10, self.old, due)

    def test_matching_whole_mix_is_not_enough(self):
        stems = [(10, 0, self.old), (11, 0, self.old.copy())]
        with self.assertRaises(ValueError):
            audit.diagnostic(stems, 10, self.old, 12000)

    def test_aliases_keep_event_ids_not_extra_movies(self):
        ch = dict(event="wheel", result="a", transition=41, start_frame=20, source_events=["b", "c"])
        self.assertEqual(audit.presentation("41", ch, {"a": ["a", "z"]}), (["a", "z"], 41))
        self.assertEqual(audit.presentation("4", ch, {}), (["b", "c"], 20))
        self.assertEqual(audit.presentation("8", ch, {}), (["wheel"], 20))

    def test_direct_and_callback_boundaries(self):
        z = dict(family="family", event="x", slot=3, a_request=438, b_request=439, a_parent=464, b_parent=464,
                 a_order=0, b_order=0, a_start=0, b_start=35200, a_sha256="a", b_sha256="b",
                 nominal_overlap=35724, projected_overlap=35036, screen="target", kind="SAME_ROOT_SEQUENCE",
                 raw_stops="464@43:w1=0", shared_ge_minus48_10ms=45, full_pcm_equal=False)
        old = {k: str(v) for k, v in z.items()}
        state = {"family": "AUDIENCE_CODE_AUDIT"}
        self.assertEqual(audit.reconcile([old, old | {"b_order": ""}], [z], state), (1, 1))
        for bad in ([old, old], [old | {"b_request": "440"}], [old | {"b_order": ""}]):
            with self.assertRaises(ValueError):
                audit.reconcile(bad, [z], state)
