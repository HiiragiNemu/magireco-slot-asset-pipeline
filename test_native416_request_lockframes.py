import struct
import unittest

from tools.frida_runtime_probe import audit_native416_request_lockframes as locks


class RequestMode(unittest.TestCase):
    def test_ctrl_fields_are_indices(self):
        val = struct.pack("<III", 1, 0, 1).hex()
        self.assertEqual(locks.lock([val], [b"LockFrame", b"15"]), 15)
        self.assertIsNone(locks.lock([], []))
        for bad in (b"0", b"NaN", b"12.5", b"-1", b"01", b"4294967295"):
            with self.assertRaises(ValueError):
                locks.lock([val], [b"LockFrame", bad])
        with self.assertRaises(ValueError):
            locks.lock([val, val], [b"LockFrame", b"15"])
        with self.assertRaises(ValueError):
            locks.lock([val], [b"Other", b"15"])

    def test_earlier_mode_and_backtracking(self):
        row = {7: "C", 1: "A", 4: "B"}
        self.assertEqual(locks.initial(row, 0), [])
        self.assertEqual(locks.initial(row, 6), [(1, "A", "SCENE_ONLY"), (4, "B", "ACTIVE_IF_CHANGED")])
        self.assertEqual(locks.initial(row, 8)[-1], (7, "C", "ACTIVE_IF_CHANGED"))

    def test_repeated_code_is_not_a_second_direct_sound_trigger(self):
        self.assertEqual(locks.initial({6: "X", 7: "X"}, 8),
                         [(6, "X", "SCENE_ONLY"), (7, "X", "ACTIVE_IF_CHANGED")])
        with self.assertRaises(ValueError):
            locks.initial({7: "X"}, 9)
