import unittest

from tools.frida_runtime_probe import audit_ac0912_counter_registration as reg


def sample(**cols):
    row = {f"slot_{i}": "" for i in range(9)}
    row.update(row="0", slot_2="wheel", slot_4="result")
    row.update(cols)
    return list(reg.arrivals(row))


class Registration(unittest.TestCase):
    def test_seek_empty_last_slot(self):
        rows = sample(slot_1="entry", slot_7=reg.counter.COUNTER)
        self.assertEqual(rows[8][0]["counter"], "ACTIVE_IF_CHANGED")
        self.assertEqual(rows[8][0]["effective"], 7)
        self.assertEqual(rows[0][1], [])

    def test_seek_entry_is_not_direct_counter(self):
        rows = sample(slot_0="button", slot_7=reg.counter.COUNTER, slot_8="entry")
        self.assertEqual(rows[7][0]["counter"], "ACTIVE_IF_CHANGED")
        self.assertEqual(rows[8][0]["counter"], "SCENE_ONLY")
        self.assertEqual(rows[8][0]["event"], "entry")
        self.assertIn(reg.counter.COUNTER, rows[8][0]["scene_only"])

    def test_no_counter_and_no_guessed_prefix(self):
        self.assertTrue(all(z["counter"] == "ABSENT" for z, _ in sample(slot_8="entry")))
        with self.assertRaises(ValueError):
            reg.paired_rows([])

    def test_category31_earlier_branch_wins(self):
        self.assertEqual(reg.query.request(31, 32, 1, {"2aa"}), 8)
        self.assertEqual(reg.query.request(31, 32, 1, {"2aa", "282"}), 7)
        self.assertEqual(reg.query.request(31, 32, 2, {"2aa"}), 2)
