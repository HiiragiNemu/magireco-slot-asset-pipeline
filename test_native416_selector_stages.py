import unittest
from types import SimpleNamespace

import numpy as np

from tools.frida_runtime_probe import audit_native416_selector_stages as p


class TestStages(unittest.TestCase):
    def test_bounds_and_the_second_selector_of_an_active_row(self):
        self.assertEqual([p.trigger_after_replay(i, False) for i in range(9)], [5, 6, 0, 1, 2, 3, 4, 5, 5])
        self.assertEqual(p.trigger_after_replay(65535, True), 6)
        for v in (False, 1.5, 65536, -1):
            with self.assertRaises(ValueError):
                p.trigger_after_replay(v, False)

    def test_empty_stage_is_not_a_new_request_or_a_duration(self):
        names = {3: "intro", 8: "prep", 17: "action", 33: "stop"}
        row = [3, 0, 8, 0, 17, 0, 0, 33, 0]
        self.assertEqual(p.replay_row(row, names, [0, 1, 2, 3, 4, 7, 8]),
                         [(0, 0, "intro", True), (1, 0, "intro", False), (2, 2, "prep", True),
                          (3, 2, "prep", False), (4, 4, "action", True),
                          (7, 7, "stop", True), (8, 7, "stop", False)])
        self.assertEqual(p.replay_row(row, names, [0, 4])[-1], (4, 4, "action", True))
        row[:3] = [0, 3, 0]
        self.assertEqual(p.replay_row(row, names, [0, 1, 2, 3])[::3],
                         [(0, None, "", False), (3, 1, "intro", False)])
        row[2] = 3
        self.assertTrue(p.replay_row(row, names, [1, 2])[-1][-1])  # index, not code equality
        with self.assertRaises(ValueError):
            p.replay_row(row+[0], names, [1])
        with self.assertRaises(ValueError):
            p.replay_row(row, names, [9])

    def test_immediate_branch_sign_and_register_calls(self):
        words = np.array([0x14000002, 0x97FFFFFF, 0xD63F0100, 0x94000000, 0x54000000], dtype="<u4")
        pc, destinations = p.branch_targets(words, 0x8000)
        self.assertEqual(pc.tolist(), [0x8000, 0x8004, 0x800c])
        self.assertEqual(destinations.tolist(), [0x8008, 0x8000, 0x800c])

    def test_never_infer_getter_argument_across_branch_or_clobber(self):
        def op(kind, arg):
            return SimpleNamespace(address=64, mnemonic=kind, op_str=arg)
        arg = op("mov", "w0, #0xa")
        self.assertEqual(p.flag_argument([arg, op("strh", "wzr, [x19, x20]")]), (64, 10))
        for bad in [op("bl", "#0x8"), op("ldr", "x0, [x8]"), op("mov", "w0, w2")]:
            with self.assertRaises(ValueError):
                p.flag_argument([arg, bad])
        with self.assertRaises(ValueError):
            p.flag_argument([])


if __name__ == "__main__":
    unittest.main()
