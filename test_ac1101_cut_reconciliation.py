import unittest

from tools.frida_runtime_probe import audit_ac1101_cut_reconciliation as audit


class CutTest(unittest.TestCase):
    def test_exact_sample_bridge(self):
        table = dict(prior=10, prior_end=13, shift=4)
        self.assertEqual(audit.move_span(16001, 20800, table, 1600), (22401, 27200))
        for a, b in ((15999, 20800), (16000, 20801), (16000, 16000)):
            with self.assertRaisesRegex(ValueError, "crosses"):
                audit.move_span(a, b, table, 1600)

    def test_no_alias_to_unproven_extension(self):
        with self.assertRaisesRegex(ValueError, "lost"):
            audit.map_parent([dict(event="a", local=0, rgb="x", out=0, basis="OUTSIDE_PARENT_KEEP_FOR_STUDY")],
                             [], [dict(event="b", local=0, rgb="x")])

    def test_new_picture_must_be_accounted_for(self):
        frame = dict(event="a", local=0, rgb="x", out=0, basis="CONDITIONAL_PARENT")
        prior = dict(event="a", local=0, expected_rgb="x")
        extra = dict(event="a", local=1, rgb="x")
        direct, alias = audit.map_parent([frame], [prior], [extra])
        self.assertFalse(direct["alias"])
        self.assertTrue(alias["alias"] and alias["picture_only"])
        with self.assertRaisesRegex(ValueError, "lost"):
            audit.map_parent([frame], [prior], [dict(extra, rgb="y")])

    def test_ambiguous_prior_does_not_override_parent(self):
        with self.assertRaisesRegex(ValueError, "contradictory"):
            audit.map_parent([], [dict(event="a", local=0, expected_rgb="x")],
                             [dict(event="a", local=0, rgb="y")])
