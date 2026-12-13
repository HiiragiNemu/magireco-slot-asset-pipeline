import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_entry_effects as effects


class RestaurantClocks(unittest.TestCase):
    def test_both_planes_use_decoded_ordinal(self):
        g = "[0:v:0]vflip,setpts=PTS-STARTPTS[c];[0:v:1]vflip,setpts=PTS-STARTPTS[a];[c][a]alphamerge[out]"
        normalized = effects.normalized(g, 1)
        self.assertEqual(normalized.count("settb=1/30,setpts=N"), 2)
        for changed in [g.replace("alphamerge", "copy"), g.replace("vflip", "copy", 1)]:
            with self.assertRaises(ValueError):
                effects.normalized(changed, 1)

    def test_editorial_hold_is_not_a_missing_origin_frame(self):
        expected = np.minimum(np.arange(165), 86).reshape(-1, 1)
        previous = expected.copy()
        previous[1:22] -= 1
        previous[23:] -= 1
        result = effects.clocks("entry", previous, expected)
        self.assertEqual((result["held"], result["old_unique"], result["new_unique"]), (78, 85, 87))
        self.assertEqual(result["repeat_first"], [0, 22])
        previous[99] = 17
        with self.assertRaises(ValueError):
            effects.clocks("entry", previous, expected)

    def test_wrong_phase_is_not_a_pass(self):
        first = np.arange(180).reshape(-1, 1)
        prior = np.maximum(0, first-1)
        self.assertEqual(effects.clocks("premia", prior, first)["repeat_first"], [3237])
        for bad in [first, np.roll(prior, 1, axis=0), prior[:-1]]:
            with self.assertRaises(ValueError):
                effects.clocks("premia", bad, first)

    def test_child_positions_respect_parent_limit(self):
        for a, b, cut, used in [(60, 260, 180, 120), (60, 260, 260, 200), (398, 488, 471, 73),
                                (488, 548, 471, 0), (410, 474, 471, 61)]:
            self.assertEqual(effects.samples_for_cut(a, b, cut), used)
        with self.assertRaises(ValueError):
            effects.samples_for_cut(22, 22, 87)

    def test_reuse_does_not_extend_the_food_cut(self):
        rows = [dict(identity="patch:1806", event="ac0908_016" if not i else f"alt_{i}", first="60", end="260",
                     status="STRUCTURAL_KEY", source="ac8040_premia_EF_LP", cut_frames="180" if i < 21 else "260")
                for i in range(31)]
        result = effects.premia_scope(rows)
        self.assertEqual(result[0]["outside_parent"], 80)
        self.assertFalse(result[0]["runtime_display_verified"])
        rows[0]["cut_frames"] = "260"
        with self.assertRaises(ValueError):
            effects.premia_scope(rows)


if __name__ == "__main__":
    unittest.main()
