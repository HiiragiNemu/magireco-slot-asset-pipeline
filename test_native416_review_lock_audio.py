import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_review_lock_audio as audit


class WatchAudio(unittest.TestCase):
    def test_same_mix_distinguishes_removed_tail_from_retained(self):
        rng = np.random.default_rng(42)
        first, second, noise = rng.normal(size=(3, 96000, 2)).astype("f4")
        for delay in (971, 972, 978, 980):
            for retain in (True, False):
                mix = np.zeros((180000, 2), "f4")
                n = len(first) if retain else 47200
                mix[:n] += first[:n]
                i = delay*48
                mix[i:i+len(second)] += second
                mix[16800:16800+len(noise)] += noise
                measured, neg = audit.fit(first, second, noise, mix*.47, delay)
                self.assertEqual(measured["old_tail_supported"], retain)
                self.assertFalse(neg["old_tail_supported"])
                self.assertEqual((measured["post"]["start"], measured["post"]["finish"]), (47200, 71200))
                self.assertAlmostEqual(measured["post"]["gain"], .47 if retain else 0)

    def test_wrong_window_and_indistinguishable_source(self):
        empty = np.zeros((180000, 2), "f4")
        for delay in (800, 972):
            with self.assertRaises(ValueError):
                audit.fit(empty[:80000], empty[:80000], empty[:80000], empty, delay)

    def test_sequence_requires_same_slot_and_excludes_other_stop(self):
        ops, words, slots = [], [], {}
        for n, (leaf, slot, delay) in enumerate(((804, 3, 0), (797, 4, 0), (421, 4, 978), (796, 3, 350))):
            ops.append(dict(command_index=n, request=804, operation="PLAY" if n else "STOP_CHANNEL",
                            ref20=leaf, nominal_slots_1=slot, delay_ms=delay, priority_w4=0,
                            sound_id=leaf, bus="SE" if n else ""))
            slots[leaf] = (0, 0, slot)
            raw = [0]*22
            raw[:6] = [slot-1, 0, 1 if n else 2, delay, 0, int(n > 0)]
            raw[18], raw[20] = 2 if n else 0, leaf
            words.append(raw)
        self.assertEqual(audit.sequence(ops, {804: words}, slots), (804, 421, 978))
        for index, value in ((0, 4), (2, 3)):
            old = words[index][0]
            words[index][0] = value-1
            changed = [dict(z) for z in ops]
            changed[index]["nominal_slots_1"] = value
            with self.assertRaises(ValueError):
                audit.sequence(changed, {804: words}, slots)
            words[index][0] = old

    def test_duplicated_route_is_not_coverage(self):
        chapters = [dict(result=str(i)) for i in range(14)]
        rows = [dict(row=str(i), representative=str(i%14)) for i in range(244)]
        rows[-1]["row"] = "0"
        with self.assertRaisesRegex(ValueError, "result population"):
            audit.route_map(rows, {}, chapters, {})
