import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_story11_overlap as m


class TestStory11(unittest.TestCase):
    def test_bounds_agree_with_full_integer_search(self):
        random = np.random.default_rng(42)
        for block in (1, 4, 8, 24):
            for n in range(1, 12):
                a = random.integers(0, 256, (n, 24), np.uint8)
                b = random.integers(0, 256, (20, 24), np.uint8)
                b[-n:] = a
                expected = sorted((int(np.abs(a.astype(np.int16)-b[i:i+n]).sum()), i)
                                  for i in range(len(b)-n+1))[:2]
                self.assertEqual(m.closest_two(a, b, block)[0], expected)

    def test_ties_and_cancelling_error(self):
        a = np.array([[0, 255]], np.uint8)
        b = np.array([[255, 0], [0, 255], [0, 255]], np.uint8)
        self.assertEqual(m.closest_two(a, b, 2), ([(0, 1), (0, 2)], 3))
        with self.assertRaises(ValueError):
            m.closest_two(a, b, 3)

    def test_closed_gop_reorders_without_assuming_coded_order(self):
        def frame(t, kind):
            return m.PIC+((t << 6) | (kind << 3)).to_bytes(2, "big")+b"zz"
        header = m.SEQ+b"header"+m.GOP+b"abc@"
        s = header+frame(0, 1)+frame(2, 2)+frame(1, 3)+m.END
        ordered = m.presentation(s, 3)
        self.assertEqual([(z[1], z[3]) for z in ordered], [(0, "I"), (2, "B"), (1, "P")])
        for bad in (s[:-1], s.replace(b"@", b"x", 1), s.replace(frame(1, 3), frame(2, 3)),
                    s.replace(frame(2, 2), frame(3, 2))):
            with self.assertRaises(ValueError):
                m.presentation(bad, 3)

    def test_duplicate_identity_is_not_a_valid_binding(self):
        with self.assertRaises(ValueError):
            m.one([dict(id="a")]*2, "id", "a")
