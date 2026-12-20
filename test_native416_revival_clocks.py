import unittest

from tools.frida_runtime_probe import audit_native416_revival_clocks as audit


class RevivalTests(unittest.TestCase):
    def test_only_digital_zero_crosses_secondary_cut(self):
        edge = audit.endpoints(504000, 423973, 404543, 920000)
        self.assertEqual((edge["eos_minus_cut"], edge["signal_minus_cut"]), (7973, -11456))
        self.assertEqual(edge["zero_tail"], 19429)
        self.assertEqual(audit.endpoints(10, 4, 3, 14)["signal_minus_cut"], 0)
        self.assertIsNone(audit.endpoints(10, 4, -1, 14)["signal_minus_cut"])

    def test_closed_bounds_and_missing_reference(self):
        with self.assertRaises(ValueError):
            audit.endpoints(10, 4, 4, 15)
        with self.assertRaises(ValueError):
            audit.followups([], [], {})
