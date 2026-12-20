import unittest

from tools.frida_runtime_probe import audit_native416_ranch_clock_signatures as audit


class SignaturesTest(unittest.TestCase):
    def test_equivalent_on_loop_boundary(self):
        self.assertEqual(audit.trajectory(59, 535), audit.trajectory(259, 535))
        self.assertEqual(audit.trajectory(258, 3), (259, 60, 61))

    def test_reset_not_identifiable_after_lead(self):
        seq = audit.trajectory(None, 535)
        close = audit.trajectory(199, 535)
        self.assertTrue(all(x != y for x, y in zip(seq[:60], close[:60])))
        self.assertEqual(seq[60:], close[60:])
        self.assertNotEqual(seq[60:], audit.trajectory(198, 535)[60:])

    def test_other_domains_rejected(self):
        for k in (-1, 260, False, 2.5):
            with self.assertRaises(ValueError):
                audit.trajectory(k, 535)

    def test_domain_count(self):
        paths = {audit.trajectory(k, 474) for k in [None, *range(260)]}
        self.assertEqual(len(paths), 260)
        self.assertEqual(len({p[60:] for p in paths}), 200)
