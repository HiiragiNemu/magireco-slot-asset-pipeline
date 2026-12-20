from unittest import TestCase

from tools.frida_runtime_probe import audit_ac5102_prefix_boundaries as p


class PrefixTests(TestCase):
    def test_exact_half_open_eos(self):
        self.assertEqual(p.partition(10, 5, 15), (5, 0))
        self.assertEqual(p.partition(10, 6, 15), (5, 1))
        self.assertEqual(p.partition(10, 4, 15), (4, 0))
        with self.assertRaises(ValueError):
            p.partition(15, 1, 15)

    def variants(self):
        return [dict(base="B", body="body", intro="intro", button=str(i), before=165, after=186,
                     prior_clock=k, prior_and_drafts="draft"+k, speaker="P", event=f"e{i}")
                for i, k in enumerate("aaab")]

    def test_voice_clock_splits_an_identical_picture(self):
        result, = p.groups(self.variants())
        self.assertEqual(result["repeated_image_ticks"], 495)
        self.assertEqual(result["repeated_prior_ticks"], 330)
        self.assertEqual(result["prior_classes"], "e0|e1|e2;e3")
        self.assertFalse(result["delete_allowed"])

    def test_partition_changes_even_if_counts_match(self):
        v = self.variants()
        v[0]["prior_and_drafts"], v[3]["prior_and_drafts"] = v[3]["prior_and_drafts"], v[0]["prior_and_drafts"]
        with self.assertRaises(ValueError):
            p.groups(v)

    def test_missing_or_different_variants(self):
        v = self.variants()
        with self.assertRaises(ValueError):
            p.groups(v[:-1])
        v[-1]["intro"] = "changed"
        with self.assertRaises(ValueError):
            p.groups(v)
