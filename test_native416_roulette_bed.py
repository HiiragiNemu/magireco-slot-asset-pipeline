import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_roulette_bed as ar


class BedTest(unittest.TestCase):
    def test_exact_or_restarted(self):
        mix = np.random.default_rng(42).standard_normal((11*1600, 2))
        intro = mix[:5*1600]
        self.assertEqual(ar.local_check(mix, mix, intro, 6, 3)["direct"], 1.)
        restarted = mix.copy()
        restarted[6*1600:9*1600] = intro[:4800]
        for bad in (restarted, np.roll(mix, 1600, axis=0)):
            with self.assertRaises(ValueError):
                ar.local_check(mix, bad, intro, 6, 3)

    def test_silence_is_not_continuity(self):
        with self.assertRaises(ValueError):
            ar.compare(np.zeros((10, 2)), np.ones((10, 2)))
        self.assertLess(ar.levels(np.zeros((480, 2))), -120)
        self.assertEqual(ar.levels(np.full((480, 2), .001)), -60.)

    def test_sample_boundaries(self):
        voice = dict(event="a", request="v", bus="VOICE", start="1600", end="3199")
        page = dict(event="a", request="v", new_start="1", new_end="2")
        self.assertEqual(ar.match_captions([voice], [page])[0]["margin"], 1)
        for changes in (dict(end=3201), dict(start=1601), dict(bus="SE")):
            with self.assertRaises(ValueError):
                ar.match_captions([dict(voice, **changes)], [page])
        with self.assertRaises(ValueError):
            ar.match_captions([voice]*2, [page]*2)

    def test_mutually_exclusive_options_rejected_in_route(self):
        cuts = [dict(event=e, start_frame=i) for i, e in enumerate(
            [*ar.ctl.ROULETTE, *(str(j) for j in range(13))])]
        with self.assertRaisesRegex(ValueError, "fused options"):
            ar.timing(cuts, [None]*ar.ctl.N, [dict(path="|".join(ar.ctl.ROULETTE))]*22)


if __name__ == "__main__":
    unittest.main()
