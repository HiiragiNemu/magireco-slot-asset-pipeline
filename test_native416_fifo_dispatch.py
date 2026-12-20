import unittest
from dataclasses import replace

from tools.frida_runtime_probe import audit_native416_fifo_dispatch as audit


class TestFifo(unittest.TestCase):
    def setUp(self):
        self.result = audit.Node(1, 2, 464, 419, 710, 1, 0, 2, 419, 1005, "SE", "a")
        self.stop = audit.Node(1, 5, 464, 464, 700, 2, 0, 0, audit.WILDCARD, 0, "", "")

    def test_lower_delay_is_not_an_order_key(self):
        self.assertEqual([audit.clk.event_tick(n) for n in (700, 710, 719)], [43, 43, 44])
        self.assertEqual(audit.normal_batch([self.stop, self.result]), ([self.result, self.stop], None))
        before = replace(self.stop, command=0)
        self.assertEqual(audit.normal_batch([self.result, before]), ([before, self.result], self.result))

    def test_zero_delay_both_visit_but_only_one_pointer(self):
        x = replace(self.result, order=0, command=4, leaf=1543, delay=0)
        y = replace(x, order=1, command=0, leaf=1533)
        self.assertEqual(audit.normal_batch([y, x]), ([x, y], y))
        self.assertEqual(audit.normal_batch([y, replace(x, leaf=y.leaf)])[1], y)
        stop = replace(self.stop, delay=0, order=0)
        self.assertEqual(audit.normal_batch([y, stop]), ([stop, y], y))

    def test_due_equal_priority_replaces_play_not_stop(self):
        x = replace(self.result, command=3, leaf=420, delay=700)
        self.assertEqual(audit.normal_batch([x, self.result]), ([x], x))
        self.assertEqual(audit.normal_batch([self.stop, x, self.result]), ([x, self.stop], None))

    def test_no_generalization(self):
        for other in (replace(self.stop, delay=719), replace(self.stop, target=419),
                      replace(self.stop, opcode=4), replace(self.stop, parent=0x813), self.result):
            with self.assertRaises(ValueError):
                audit.normal_batch([self.result, other])
        for bad in (dict(bus="BGM"), dict(priority=1), dict(flags=258), dict(sid=152)):
            with self.assertRaises(ValueError):
                audit.normal_batch([replace(self.result, **bad)])

    def test_evidence_sites_covered(self):
        for blocks, sites in ((audit.GAME_BLOCKS, audit.GAME), (audit.RUNTIME_BLOCKS, audit.RUNTIME)):
            for addr in sites:
                self.assertEqual(sum(lo <= addr < hi for lo, hi, _, _ in blocks), 1)
            for lo, hi, name, digest in blocks:
                self.assertTrue(lo < hi and lo % 4 == hi % 4 == 0 and name and len(bytes.fromhex(digest)) == 32)
