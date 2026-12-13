import unittest

from tools.frida_runtime_probe import audit_native416_zero_loop as motion


class ZeroLoopTests(unittest.TestCase):
    def run_clock(self, n, start, end, persistent, **kw):
        h = dict(scene_frame_count=n, scene_start_frame=0, scene_end_frame_inclusive=n-1,
                 scene_loop_frame=0, frame_rate=30)
        options = dict(transferred=False, same_player_size=True)
        options.update(kw)
        return motion.samples([start, start+n-1]*3+[-1], [0, 3, persistent], h, end, **options)

    def test_346_first_pass_is_not_repeated_at_wait(self):
        self.assertEqual(self.run_clock(346, 0, 407, 0), (list(range(346)), []))

    def test_exact_edge_and_wrap(self):
        self.assertEqual(self.run_clock(4, 5, 9, 1), ([0, 1, 2, 3], []))
        self.assertEqual(self.run_clock(4, 5, 15, 1), ([0, 1, 2, 3], [0, 1, 2, 3, 0, 1]))

    def test_no_persistence_or_player_guesses(self):
        for opts in (dict(transferred=True), dict(same_player_size=False), dict(transferred=None)):
            with self.assertRaises(ValueError):
                self.run_clock(60, 0, 220, 1, **opts)
        with self.assertRaises(ValueError):
            self.run_clock(5, 0, 7, 2)

    def test_different_loop_or_trimmed_interval_requires_another_model(self):
        h = dict(scene_frame_count=4, scene_start_frame=0, scene_end_frame_inclusive=3,
                 scene_loop_frame=0, frame_rate=30)
        for loop, right in ((0, 2), (1, 3)):
            with self.assertRaises(ValueError):
                motion.samples([0, 3, 0, 3, 0, right, -1], [0, 3, 1], dict(h, scene_loop_frame=loop), 9,
                               transferred=False, same_player_size=True)


if __name__ == "__main__":
    unittest.main()
