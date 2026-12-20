import unittest

from tools.frida_runtime_probe import audit_ac0912_button_predicates as b


class ButtonPredicateTests(unittest.TestCase):
    def setUp(self):
        self.rules = [dict(first=0xA72, value=31, second=0xA76, equals=34),
                      dict(first=0xA9A, value=79, second=0x1ADC, equals=3)]

    def test_partial_not_silent(self):
        values = {0xA72: 31, 0xA76: 217}
        self.assertEqual(b.decide(self.rules, values), "DEPENDS_ON_OTHER_FIELDS")
        self.assertEqual(b.decide(self.rules, {**values, 0xA9A: 0}), "NULL")
        self.assertEqual(b.decide(self.rules, {**values, 0xA9A: 79, 0x1ADC: 3}), "RETURNS_26495")
        self.assertEqual(b.decide(self.rules, {**values, 0xA76: 34}), "RETURNS_26495")
        for val in (-1, 65536, False):
            with self.assertRaises(ValueError):
                b.decide(self.rules, {0xA9A: val})

    def test_row_number_is_not_dir_no(self):
        row = dict(dir_no="34", row="33", counter="ac0912_188", button="ac0912_190",
                   result="r", entry_button="", qb_direct_match="True")
        c = dict(row="33", slot="29", bus="VOICE", request="8209", mask_299="POTENTIAL_MASK")
        z, = b.inspect_rows(self.rules, [row], [c])
        self.assertEqual(z["full"], "RETURNS_26495")
        self.assertFalse(z["apply"])
        with self.assertRaises(ValueError):
            b.inspect_rows(self.rules, [dict(row, dir_no="33")], [c])
        with self.assertRaises(ValueError):
            b.inspect_rows(self.rules, [row], [dict(c, slot="25")])

    def test_empty_chain_rejected(self):
        with self.assertRaises(ValueError):
            b.parse_chain([], "#0x0")
