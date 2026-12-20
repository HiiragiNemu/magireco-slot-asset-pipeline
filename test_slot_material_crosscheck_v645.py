import unittest

from tools.frida_runtime_probe import slot_material_crosscheck_v645 as audit


class MaterialPolicy(unittest.TestCase):
    def test_overlap_is_union_not_sum(self):
        self.assertEqual(audit.overlap((5, 95), [(0, 60), (44, 80), (88, 100)]), 82)
        self.assertEqual(audit.overlap((1, 21), [(0, 40)] * 4), 20)
        self.assertEqual(audit.overlap((0, 95), []), 0)

    def test_adjacent_is_not_concurrent(self):
        self.assertEqual(audit.overlap((0, 95), [(95, 195)]), 0)
        self.assertEqual(audit.overlap((60, 120), [(0, 60)]), 0)
        self.assertEqual(audit.overlap((44, 104), [(0, 45)]), 1)
        with self.assertRaises(ValueError):
            audit.overlap((0, 95), [(8, 8)])

    def test_same_record_can_participate_in_both_roles(self):
        mixed = dict(role="primary", held=False, coexists_416=True)
        other = dict(mixed, coexists_416=False)
        self.assertEqual(audit.relation([mixed]), "ALONGSIDE_416")
        self.assertEqual(audit.relation([other]), "NO_416_BASE")
        self.assertEqual(audit.relation([mixed, other]), "BOTH_CONTEXTS")
        self.assertEqual(audit.relation([other, mixed]), "BOTH_CONTEXTS")

    def test_do_not_leak_a_shared_button(self):
        x = dict(role="secondary", held=False, coexists_416=False)
        self.assertEqual(audit.relation([x, dict(x, held=True)]), "HELD_CALLER")
        for sites in ([], [x]):
            with self.assertRaises(ValueError):
                audit.relation(sites)

    def test_unplaced_border_is_not_an_event(self):
        name = "ac0905_SU3_ef_waku_S_2"
        x = dict(name=name, hosts=name, named_hits="1")
        self.assertEqual(audit.named_only(x, set(), set()), "SELF_NAME")
        self.assertEqual(audit.named_only(dict(x, hosts="a"), set(), set()), "ONE_OTHER_NAME")
        self.assertEqual(audit.named_only(dict(x, hosts="a|b", named_hits="2"), set(), set()), "SEVERAL_NAMES")
        for sample, hosts, names in [(x, {name}, set()), (x, set(), {name}),
                                     (dict(x, hosts="a|a", named_hits="2"), set(), set()),
                                     (dict(x, hosts="", named_hits="0"), set(), set())]:
            with self.assertRaises(ValueError):
                audit.named_only(sample, hosts, names)

    def test_completeness_is_not_voice_count(self):
        self.assertEqual(audit.page_status("EXACT", "a", "2685"), "VOICE_TEXT")
        self.assertEqual(audit.page_status("EXACT", "b", ""), "TEXT_NO_NEW_CALL")
        self.assertEqual(audit.page_status("LABEL_ONLY", "", "2696"), "WORDING_OPEN")
        self.assertEqual(audit.page_status("EMPTY_NO_CALL", "", ""), "EMPTY")

    def test_do_not_substitute_labels_or_false_requests(self):
        for origin, value, request in [("LABEL_ONLY", "guessed", "2686"), ("EMPTY_NO_CALL", "", "2697"),
                                       ("EXACT", "   ", "2685"), ("LABEL_ONLY", "", ""), ("UNKNOWN", "a", "")]:
            with self.assertRaises(ValueError):
                audit.page_status(origin, value, request)

    def test_repeated_effect_occurrences_must_keep_event_context(self):
        page = dict(event="ac1203_020", origin="secondary", request="947")
        self.assertNotEqual(audit.audio_key(page), audit.audio_key(dict(page, event="ac1203_021")))
        self.assertNotEqual(audit.audio_key(page), audit.audio_key(dict(page, origin="primary")))


if __name__ == "__main__":
    unittest.main()
