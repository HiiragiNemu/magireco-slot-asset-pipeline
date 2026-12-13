import unittest

from tools.frida_runtime_probe import audit_native416_challenge_layers as challenge


class ChallengeClockTests(unittest.TestCase):
    def project(self, start=0, n=61, flags=(0, 2, 1), cut=262, loop=0):
        header = dict(scene_frame_count=n, scene_loop_frame=loop)
        key = dict(fields=[start, start+n-1]*3+[-1], flags=list(flags))
        return challenge.classify_motion(header, key, cut)

    def test_mode2_persistent_and_no_cross_row_join(self):
        _, seq = self.project()
        self.assertEqual(len(seq), 262)
        self.assertEqual(seq, list(range(61))*4+list(range(18)))
        _, standalone = self.project(n=174, cut=61)
        self.assertEqual(standalone, list(range(61)))

    def test_clipped_not_full_length(self):
        _, seq = self.project(start=159, n=174)
        self.assertEqual(seq, list(range(103)))
        self.assertEqual(self.project(start=346, n=178, cut=407)[1], list(range(61)))

    def test_stop_when_not_persistent(self):
        _, seq = self.project(start=114, n=63, flags=(0, 2, 0))
        self.assertEqual(seq, list(range(63)))

    def test_mode3_zero_loop_not_borrowed_from_mode2(self):
        self.assertEqual(self.project(n=346, flags=(0, 3, 0), cut=407), ("MODE3_ZERO_LOOP_UNRESOLVED", []))
        with self.assertRaises(ValueError):
            self.project(flags=(0, 3, 1))

    def test_cut_does_not_activate_out_of_window(self):
        for kw in (dict(start=262), dict(start=-1), dict(loop=1), dict(n=0)):
            with self.assertRaises(ValueError):
                self.project(**kw)


if __name__ == "__main__":
    unittest.main()
