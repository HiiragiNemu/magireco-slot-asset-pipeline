import unittest

from tools.frida_runtime_probe import material_comparison_v629 as c


class CatalogueBoundary(unittest.TestCase):
    def test_only_allowlisted_ids_are_exhibited(self):
        self.assertEqual(len(c.INCLUDED), 11)
        self.assertEqual(len(c.SECTIONS), 6)
        for key in c.INCLUDED:
            self.assertEqual(c.classify(key, "", ""), "MATERIAL_SUPPLEMENT")
            with self.assertRaises(ValueError):
                c.classify(key, "prior", "prior")
        with self.assertRaises(ValueError):
            c.classify("not_in_index", "", "")

    def test_internal_alias_must_match_both(self):
        self.assertEqual(c.classify("main:447", "main:445", "main:445"), "EXACT_ALIAS")
        for a, b in [("", "other"), ("other", ""), ("main:447", "main:447")]:
            with self.assertRaises(ValueError):
                c.classify("main:447", a, b)

    def test_held_queues_do_not_overlap(self):
        keys = [k for seq in c.QUEUES.values() for k in seq]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(keys), 25)
        self.assertTrue(set(keys).isdisjoint(c.INCLUDED))
        self.assertEqual(c.classify("main:1260", "", ""), "SAME_AS_NAMED_EVENT")
        self.assertEqual(c.classify("patch:571", "", ""), "OPACITY_NOT_RGB")
        self.assertEqual(c.classify("main:4191", "", ""), "COMPARE_FIRST_EDITION_U071")

    def test_alias_never_confers_placement_on_a_material(self):
        x = dict(identity="main:1209", events="", catalogue_id="", material_state="NO_EVENT_PLACEMENT",
                 story_credit="False", render_allowed="False", embedded="ABSENT",
                 source_decision="NO_NAMED_EDGE_CHECK_DYNAMIC_OR_UNUSED")
        raw = dict(hosts="[]", type3="[]", same_usm='["matching_source"]', disposition=x["source_decision"])
        s = dict(use_embedded="False", events="", refs="0", sfa_packets="0")
        with self.assertRaisesRegex(ValueError, "unexpected placement"):
            c.source_check(x, raw, s, {})
