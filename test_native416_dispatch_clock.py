import tempfile
import unittest
from pathlib import Path

import numpy as np

from test_native416_shutter_stops import command, schedule
from tools.frida_runtime_probe import audit_native416_dispatch_clock as clock


class ClockTests(unittest.TestCase):
    def test_float_increment_comparison_is_not_rational_ceiling(self):
        self.assertEqual(clock.STEP_MS, 16.66666603088379)
        self.assertLess(clock.STEP_MS * 42, 700)
        self.assertEqual([clock.due_tick(ms) for ms in (0, 1, 16, 17, 50, 334, 510, 680, 700, 710, 719)],
                         [0, 1, 1, 2, 4, 21, 31, 41, 43, 43, 44])
        for ms in (*range(1, 3001), 0xffffffff):
            n = clock.due_tick(ms)
            self.assertLess((n-1)*clock.STEP_MS, ms)
            self.assertGreaterEqual(n*clock.STEP_MS, ms)

    def test_invalid_inputs(self):
        for ms in (-1, 1 << 32, True, 700., "719", None):
            with self.assertRaises(ValueError):
                clock.due_tick(ms)
        with self.assertRaisesRegex(ValueError, "classes.dex"):
            clock.dex_evidence(b"not the game")
        with self.assertRaisesRegex(ValueError, "native binary"):
            clock.elf_evidence(b"wrong", clock.ARES, {}, {}, {})

    def test_mask_is_not_applied_to_every_channel(self):
        requests, slots = schedule()
        requests[465].append(command(0, 2, 700, 465))
        for seq in requests:
            evidence = clock.bind_sequence(requests, slots, seq, (438, 439), (1035, 1036), 719)
            self.assertEqual(evidence["play_tick"], 44)
            self.assertEqual(evidence["stop_tick"], 43 if seq == 464 else None)

    def test_ambiguous_orders_rejected(self):
        for row, word, value in ((1, 18, 0x100), (0, 4, 1), (0, 2, 0x80000001),
                                 (-1, 3, 718), (-1, 21, 438), (-1, 20, 467), (1, 0, 4)):
            requests, slots = schedule()
            requests[464][row][word] = value
            with self.assertRaises(ValueError):
                clock.bind_sequence(requests, slots, 464, (438, 439), (1035, 1036), 719)
        for extra in (command(2, 2, 680, 464), command(2, 1, 123, 1234), command(2, 4, 700, 464)):
            requests, slots = schedule()
            requests[464].append(extra)
            with self.assertRaises(ValueError):
                clock.bind_sequence(requests, slots, 464, (438, 439), (1035, 1036), 719)

    def test_normal_priority_and_early_byte_are_distinct(self):
        words = [command(2, 1, 0, 2258), command(2, 1, 510, 2261)]
        words[0][5] = 100
        words[1][4] = 1
        words[1][18] = 2
        model = clock.command_model(words, 2258, 2261, 510)
        self.assertEqual(model["priorities"], [0, 1])
        self.assertEqual(model["special_flags"], [0, 0])
        self.assertEqual(model["play_tick"], 31)
        self.assertIsNone(model["stop_tick"])

    def test_residual_uses_export_alignment_not_the_predicted_onset(self):
        rng = np.random.default_rng(42)
        first, second, se = rng.normal(size=(3, 70236, 2))
        requests, slots = schedule()
        model = clock.bind_sequence(requests, slots, 464, (438, 439), (1035, 1036), 719)
        base = np.zeros_like(first)
        base[719*48:] += second[:-719*48]
        base[710*48:] += se[:-710*48]
        for last, supported in ((34400, False), (35200, False), (len(first), True)):
            mix = base.copy()
            mix[:last] += first[:last]
            proof = clock.fit_sequence(first, second, mix, model, [(710*48, se)])
            self.assertEqual(proof["gap"]["start"], 34400)
            self.assertEqual(proof["post"]["start"], 35200)
            self.assertEqual(proof["old_tail_supported"], supported)
            self.assertEqual(proof["post"]["gain"], float(supported))
        with self.assertRaises(ValueError):
            clock.fit_sequence(first, second, base[:100], model, [])

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d)
            sentinel = target/"DISPATCH.json"
            sentinel.write_bytes(b"old")
            with self.assertRaisesRegex(ValueError, "preserve immutable"):
                clock.publish({}, target)
            self.assertEqual(sentinel.read_bytes(), b"old")
