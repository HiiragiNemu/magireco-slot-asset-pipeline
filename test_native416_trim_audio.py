import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_trim_audio as audit


class TrimAudioTest(unittest.TestCase):
    def test_decoded_residual_does_not_change_master(self):
        base = np.zeros((audit.SPF, 2), "<f4")
        decoded = base.copy()
        decoded[-3:, 1] = 1e-8
        self.assertEqual(3, audit.compare_end(base, decoded, base)["decoded_nonzero"])
        self.assertEqual(0, audit.compare_end(base, base, base)["decoded_nonzero"])
        with self.assertRaises(ValueError):
            audit.compare_end(decoded, base, base)

    def test_refuse_internal_residual_and_bad_lengths(self):
        base = np.zeros((audit.SPF, 2), "<f4")
        inner = base.copy()
        inner[-3, 0] = 0.5
        for a, b, c in ((base, inner, base), (base, base[:-1], base), (base[:1],)*3, (base, base+np.nan, base)):
            with self.assertRaises(ValueError):
                audit.compare_end(a, b, c)


if __name__ == "__main__":
    unittest.main()
