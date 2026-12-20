"""Counter mapping tests without any local asset requirement."""
import unittest

from tools.frida_runtime_probe import audit_ac0912_counter_choices as m


class CounterSlots(unittest.TestCase):
    def setUp(self):
        self.table = {k: dict(target=t, ids=tuple(range(159, 163)) if not j else
                              tuple(range(153+j*10, 163+j*10)))
                      for j, (k, t) in enumerate(zip(m.ORDER, m.counter.TARGETS))}
        self.table[234] = dict(target=self.table[233]["target"]+"_sub", ids=tuple(range(220, 224)))
        self.names = {159+j: self.table[233]["target"]+"_"+p for j, p in enumerate(m.PLACES)}
        self.names.update({163+10*j+i: f"ac8050_tx_count_uwa_{p}_suji_{i:02d}"
                           for j, p in enumerate(m.PLACES) for i in range(10)})

    def test_bad_slot_and_wrong_variant_rejected(self):
        m.bind(self.table, self.names)
        for k in m.ORDER:
            with self.subTest(slot=k), self.assertRaisesRegex(ValueError, "mismatched physical"):
                test = dict(self.table)
                test[k] = dict(test[k], ids=test[234]["ids"] if k == 233 else test[k]["ids"][::-1])
                m.bind(test, self.names)

    def test_missing_is_not_last(self):
        self.assertEqual(m.vector(0, self.table), (159, 163, None, None, None))
        self.assertEqual(m.vector(12, self.table), (160, 165, 174, None, None))
        self.assertEqual(m.vector(10000, self.table), (162, 163, 173, 183, 193))
        self.assertEqual(m.vector(65535, self.table), m.vector(5535, self.table))
        self.assertNotEqual(m.vector(10001, self.table), m.vector(1, self.table))

    def test_full_domain(self):
        values = {m.vector(i, self.table) for i in range(65536)}
        self.assertEqual(len(values), 11000)
        self.assertEqual({i for v in values for i in v if i is not None}, set(range(159, 203)))

    def test_short_selector_table(self):
        with self.assertRaisesRegex(ValueError, "selector header"):
            m.selectors(bytes(44), self.names)
