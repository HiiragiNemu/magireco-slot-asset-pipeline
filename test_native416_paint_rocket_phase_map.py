import unittest

from tools.frida_runtime_probe import audit_native416_paint_rocket_phase_map as phase


class BranchPhaseMap(unittest.TestCase):
    def test_outside_uses_last_reached_not_eof(self):
        held, continued = phase.alternatives(list("abcccccc"), list("abcab"), 3, 3)
        self.assertEqual("".join(held), "abcabbbb")
        self.assertEqual("".join(continued), "abcabcab")
        with self.assertRaises(ValueError):
            phase.alternatives(list("abcccdd"), list("abcab"), 3, 3)
        with self.assertRaises(ValueError):
            phase.alternatives(list("abccccc"), list("abcbb"), 3, 3)

    def test_alias_inside_first_pass(self):
        kept, extended = phase.alternatives(list("abccc"), list("abcabc")[:-1], 3, 3)
        self.assertEqual(kept, extended)

    def test_trim_depends_on_new_picture_too(self):
        z = dict(old="1", retained_source="0", silent="True", text="False")
        a = ("a", phase.tails.SILENCE, phase.tails.EMPTY)
        b = ("b", *a[1:])
        self.assertEqual(phase.trial_check([a, a], [z]), [])
        self.assertEqual(phase.trial_check([a, b], [z]), [1])
        with self.assertRaises(ValueError):
            phase.trial_check([a, ("a", "changed", a[2])], [z])

    def test_voice_overlap_is_a_union(self):
        calls = [dict(group="7", bus="VOICE", new_start=a, new_end=b)
                 for a, b in ((1000, 1700), (1600, 1700), (1699, 1800), (1850, 1870))]
        self.assertEqual(phase.voice_span("7", 1, calls), 220)
        self.assertEqual(phase.voice_span("8", 1, calls), 0)


if __name__ == "__main__":
    unittest.main()
