import unittest
from tools.frida_runtime_probe import audit_native416_bank_clock_comparison as audit


class BankClockTests(unittest.TestCase):
    def test_header_size_and_channels(self):
        self.assertEqual(audit.header((3296004, 764, 717, 0, 0, 2, 0, 0), 16384),
                         (824001, 2, 550688))
        self.assertEqual(audit.header((16, 764, 1, 0, 0, 0x50002, 0, 0), 800), (4, 2, 800))
        for length, channels, size in ((15, 2, 800), (16, 1, 800), (16, 2, 799), (16, 2, 801)):
            with self.assertRaises(ValueError):
                audit.header((length, 764, 1, 0, 0, channels, 0, 0), size)

    def test_neither_prefix_nor_duration_is_an_identifier(self):
        self.assertEqual(audit.classify(False, 0, True), "PREFIX_COLLISION_WRONG_SLOT")
        with self.assertRaises(ValueError):
            audit.classify(False, -96001, False)
        self.assertEqual(audit.classify(True, -96, False), "ALIGNED")
        self.assertEqual(audit.classify(True, -97, False), "LENGTH_OUTLIER")
        self.assertEqual(audit.classify(True, 324320, False), "LENGTH_OUTLIER")
        self.assertEqual(audit.classify(True, 1, True), "ALIGNED_SHARED_PREFIX")
