import unittest
from tools.frida_runtime_probe import audit_native416_stage_slot_exits as audit


class SelectorTests(unittest.TestCase):
    def test_mask_is_not_channel(self):
        self.assertEqual(audit.targets((31, 0, 1)), (32,))
        self.assertEqual(audit.targets((1 << 31, 1, 0x40000002)), (32, 33))
        self.assertEqual(audit.targets((0, 0x8020, 0x40000004)), (38, 48))
        with self.assertRaises(ValueError):
            audit.targets((31, 1, 1))

    def test_preserve_sparse_alternatives_and_repeats(self):
        cells, hits = audit.row_slots("0:a|4:b|7:a", {"a"})
        self.assertEqual(hits, [(0, "a"), (7, "a")])
        self.assertEqual(cells[1], (4, "b"))
        self.assertEqual(audit.row_slots("2:b|3:c", {"a"})[1], [])
        with self.assertRaises(ValueError):
            audit.row_slots("4:a|4:b", set())
