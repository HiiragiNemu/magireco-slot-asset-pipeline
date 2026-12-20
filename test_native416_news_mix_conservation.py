import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_news_mix_conservation as mix


class NewsMixConservation(unittest.TestCase):
    def setUp(self):
        self.pcm = np.full((16, 2), 0.25, dtype="<f4")
        self.z = dict(original="a", unit="b", role="INTRO_ACROSS_BODY", sha256="h", bus="SE", request="q",
                      primary_sample=50, primary_length=16, old_length=16, old_sample=32,
                      stack_allowed="False", emit="False")

    def test_intersect_at_sample_resolution(self):
        def overlaps(x, y):
            return list(mix.overlap(x, y, [self.z], lambda _: self.pcm))
        self.assertEqual(overlaps(47, 50), [])
        self.assertEqual(overlaps(66, 73), [])
        self.assertEqual(overlaps(51, 56)[0]["nonzero"], 5)
        self.pcm[-1] = 0
        self.assertEqual(overlaps(65, 69)[0]["length"], 1)
        self.assertEqual(overlaps(65, 69)[0]["nonzero"], 0)

    def test_alt_cannot_mix_twice_or_include_music(self):
        def replay(*rows):
            return mix.block(rows, "a", lambda _: self.pcm, 0.5, 32, 16)
        np.testing.assert_array_equal(replay(self.z), self.pcm*0.5)
        for override in (dict(bus="BGM"), dict(request="226"), dict(stack_allowed="True"),
                         dict(old_sample=31), dict(emit="True"), dict(old_length=17),
                         dict(old_length=15, bus="VOICE")):
            with self.assertRaises(ValueError):
                replay(self.z | override)
        with self.assertRaises(ValueError):
            replay(self.z, self.z)

    def test_shorter_master_has_no_implicit_padding(self):
        with self.assertRaises(ValueError):
            mix.primary([dict(stop=3124)], [], self.pcm, .4, None)

    def test_silence_is_a_specific_source_not_a_fallback(self):
        z = dict(unit="ac7205_011", request="10391", bus="SE",
                 sha256="4B32C1CBE12ECA6C8DECC4F20315CB3256F17C4F43D57BCEA149E1F9FB9F6196")
        blank = np.zeros((160001, 2), "<f4")
        self.assertTrue(mix.zero_source(z, blank))
        for change in (dict(bus="VOICE"), dict(request="8311"), dict(sha256="other")):
            with self.assertRaises(ValueError):
                mix.zero_source(z | change, blank)
        blank[-1, 0] = 1e-8
        with self.assertRaises(ValueError):
            mix.zero_source(z, blank)


if __name__ == "__main__":
    unittest.main()
