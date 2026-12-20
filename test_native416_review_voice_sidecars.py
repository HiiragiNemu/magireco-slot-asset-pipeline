import unittest

from tools.frida_runtime_probe import audit_native416_review_voice_sidecars as audit


class SidecarsTest(unittest.TestCase):
    def row(self):
        return dict(first=3709, end=3739, frame=3708, sample=5932800, audio_samples=265756,
                    chapter_end=3876, strong_blocks=318, past_end=216156, tail_cosine=.898553)

    def test_exact_endpoint(self):
        self.assertEqual(audit.boundaries(self.row(), 3533, 5515), (3708, 3875))

    def test_respect_chapter_and_earlier_caption(self):
        for prev, following in [(3709, 5515), (3533, 3874)]:
            with self.assertRaises(ValueError):
                audit.boundaries(self.row(), prev, following)
        with self.assertRaises(ValueError):
            audit.boundaries(dict(self.row(), chapter_end=3874), 3533, 5515)

    def test_no_active_tail(self):
        self.assertEqual(audit.boundaries(dict(self.row(), strong_blocks=0), 3533, 5515), (3708, 3739))

    def test_both_clocks(self):
        self.assertEqual(audit.ms(414), 13799)
        for f in range(5516):
            for legacy in (False, True):
                self.assertEqual(audit.pg.visible(audit.ms(f), legacy), f)
