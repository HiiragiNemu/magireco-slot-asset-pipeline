import unittest

from tools.frida_runtime_probe import audit_ac0404_parent_intervals as p


class FamilyParents(unittest.TestCase):
    def test_long_caption_is_not_a_longer_parent(self):
        key = [5, 99, 5, 34, 5, 34, -1]
        w = p.key_windows(key, [0, 2, 0], 70)
        self.assertEqual((w["clipped_end"], w["past_parent"], w["conditional_end"]), (70, 30, 70))
        self.assertEqual(w["phase_zero_if_continuous"], "5|35|65")
        self.assertEqual(p.key_windows(key, [0, 2, 0], 130)["conditional_end"], 100)

    def test_bypass_only_within_the_given_parent(self):
        key = [6, 64, 6, 35, 6, 35, -1]
        w = p.key_windows(key, [0, 2, 1], 150)
        self.assertEqual((w["clipped_end"], w["conditional_end"]), (65, 150))
        for bad in ([6, 64, 6, 36, 6, 35, -1], [6, 7, 6, 35, 6, 35, -1], [6]*7):
            with self.assertRaisesRegex(ValueError, "caption"):
                p.key_windows(bad, [0, 2, 1], 150)
        with self.assertRaisesRegex(ValueError, "caption"):
            p.key_windows(key, [0, 3, 0], 150)

    def test_only_the_selected_loop_repeats(self):
        fields = [0, 141]*3+[-1]
        ticks = p.film.branch.movie_clock(fields, [0, 3, 1], 142, 103, 260)
        self.assertEqual(p.film.runs(ticks, 103, 142),
                         [[103, 142, 0], [142, 181, 0], [181, 220, 0], [220, 259, 0], [259, 260, 0]])
        self.assertEqual(p.film.runs(ticks, 0, 103), [[0, 103, 0]])
        hold = p.film.branch.movie_clock([0, 149]*3+[-1], [0, 1, 1], 150, 0, 180)
        self.assertEqual(hold[150:], [149]*30)

    def test_catalogue_name_is_not_a_movie_binding(self):
        name = "ac0404_002_c04_S_LP"
        ref = dict(identity="main:445", source=name)
        p.fam.caps.no_edge(ref, [], [], [])
        with self.assertRaisesRegex(ValueError, "new edge"):
            p.fam.caps.no_edge(ref, [], [dict(dgm_name="other", official_name="other",
                                               package="main", package_index="445")], [])
