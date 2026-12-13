import unittest

from tools.frida_runtime_probe import audit_ac0917_longform_prefixes as audit


class PrefixTests(unittest.TestCase):
    def test_distinct_audio_text_or_image_must_stop_dedup(self):
        p = [("abc", 0), ("abc", 1)]
        longer = p+[("other", 0)]
        audit.exact_prefix(p, longer, [1], [1], ["a"], ["a"])
        for v, w, t in [(p, [1], ["a"]), (p[::-1]+p, [1], ["a"]),
                        (longer, [2], ["a"]), (longer, [1], ["b"])]:
            with self.assertRaises(ValueError):
                audit.exact_prefix(p, v, [1], w, ["a"], t)

    def test_route_not_lost_and_original_timing_not_claimed(self):
        a, b = next(iter(audit.PAIRS.items()))
        order = ["pre", a, b, "post"]
        row, = audit.project({7: ["pre", a, "post"]}, order)
        self.assertEqual(row["proposed"], "pre|"+b+"|post")
        self.assertFalse(row["original_cut_length_claim"])
        for path in [["pre", "missing"], ["post", b], [a, b]]:
            with self.assertRaises(ValueError):
                audit.project({1: path}, order)

    def test_withdraw_only_bound_current_group(self):
        target = dict(group=28, family="ac0917", review_group_id=audit.GROUP)
        item = dict(group=29, family="ac0001", review_group_id="another")
        self.assertEqual(audit.restricted([target, item]), [item])
        with self.assertRaises(ValueError):
            audit.restricted([dict(target, review_group_id="other")])
        with self.assertRaises(ValueError):
            audit.restricted([target, dict(item, family="ac0917")])
        with self.assertRaises(ValueError):
            audit.restricted([target, target])
