import unittest

from tools.frida_runtime_probe import audit_ac0912_counter_evidence as c


class SceneCounterTests(unittest.TestCase):
    def test_positions(self):
        for n, expected in [(0, (0, 0, -1, -1, -1)), (10, (1, 0, 1, -1, -1)),
                            (100, (2, 0, 0, 1, -1)), (1023, (3, 3, 2, 0, 1)), (65535, (3, 5, 3, 5, 5))]:
            self.assertEqual(c.choices(n), expected)
        for n in (True, -1, 65536):
            with self.assertRaises(ValueError):
                c.choices(n)
        self.assertEqual(len(c.samples()), 16)

    def test_normal_thresholds(self):
        for q, threshold in enumerate((10, 50, 100, 300), 1049):
            self.assertEqual(c.normal(threshold-1), q)
            self.assertEqual(c.normal(threshold), q+1)

    def test_skip_is_not_normal_elapsed_time(self):
        self.assertTrue(c.eligible(-1, 0, 0, 0, False))
        self.assertFalse(c.eligible(-1, 0, 0, 0, True))
        self.assertFalse(c.eligible(0, 1, 0, 256, False))
        self.assertTrue(c.eligible(0, 1, 5, 256, True))
        self.assertFalse(c.eligible(0, 1, 5, 256, False))
        self.assertTrue(c.eligible(4, 5, 5, 256, False))

    def test_entry_not_an_ending(self):
        g = {0: "ac0912_191", 2: "wheel", 4: "result", 5: "ac0912_190", 7: "ac0912_188", 8: "entry"}
        z = {f"slot_{i}": g.get(i, "") for i in range(9)}
        z.update(row="155", title="S_uwa", entry="entry", wheel="wheel", result="result", lock_frame="40")
        self.assertEqual(c.row_scope(z, g), g)
        for k, value in (("slot_7", ""), ("lock_frame", ""), ("row", "33"), ("entry", "ac0912_191")):
            with self.assertRaises(ValueError):
                c.row_scope(dict(z, **{k:value}), g)
