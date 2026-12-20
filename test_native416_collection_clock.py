import unittest

from tools.frida_runtime_probe import audit_native416_collection_clock as edl


class CollectionClockTest(unittest.TestCase):
    def setUp(self):
        self.body = [("a", "patch:1", i, str(i)) for i in range(4)]

    def test_partial_loop_holds_last_reached_not_source_end(self):
        schedule = edl.schedule(self.body, 8, 1, 3, 10)
        self.assertEqual([0, 1, 2, 3, 1, 2, 3, 1, 1, 1], [x[-2] for x in schedule])
        self.assertEqual(["PARENT_LOOP", "EDIT_HOLD"], [schedule[j][0] for j in (7, 8)])
        with self.assertRaises(ValueError):
            edl.schedule(self.body, 8, 1, 3, 6)

    def test_source_can_outlive_cut_and_only_static_requests_can_be_shortened(self):
        output = edl.schedule(self.body, 2, 1, 3, 5)
        self.assertEqual(["SOURCE_COMPLETION", "SOURCE_COMPLETION", "EDIT_HOLD"],
                         [z[0] for z in output[2:]])
        self.assertEqual("PARENT_HOLD", edl.schedule(self.body, 7, 0, 1, 5)[-1][0])
        with self.assertRaises(ValueError):
            edl.schedule(self.body, 2, 1, 3, 3)
        for loop, mode in ((0, 3), (2, 1)):
            with self.assertRaises(ValueError):
                edl.schedule(self.body, 5, loop, mode, 6)

    def test_roundtrip_disallows_frame_holes_and_keeps_distinct_slots(self):
        bank = {(q[1], q[2]): q[3] for q in self.body}
        body = self.body+[("b", *p[1:]) for p in self.body]
        seq = edl.schedule(body, 9, 0, 1, 12)
        plan = edl.compress("7", "ev", 4, 0, seq)
        self.assertEqual(["a", "b", "b", "b"], [z["slot"] for z in plan])
        self.assertEqual([("ev", i+4, *v) for i, v in enumerate(seq)], edl.expand(plan, bank))
        plan[1]["out"] += 1
        with self.assertRaises(ValueError):
            edl.expand(plan, bank)

    def test_no_voice_trim_or_se_leak(self):
        chapter = dict(out=1, out_end=2)
        cue = dict(new_start=1600, new_end=3200, samples=1600, local=0, trimmed=1,
                   old_samples=1601, new_omitted_peak=0, bus="SE")
        edl.validate_audio(cue, chapter)
        for override in (dict(bus="VOICE"), dict(local=1), dict(new_omitted_peak=1e-10)):
            with self.assertRaises(ValueError):
                edl.validate_audio(dict(cue, **override), chapter)

    def test_repeated_frame_does_not_authorize_cut(self):
        key = ("X", edl.tails.SILENCE, edl.tails.EMPTY)
        rows = [("e1", "PRIMARY", key), ("e2", "PRIMARY", key), ("e3", "EDIT_HOLD", key)]
        repeats = edl.shared_positions("8", rows)
        self.assertEqual(["AUTHORED_PICTURE", "FIRST_SILENT_HOLD"], [q["preserve"] for q in repeats])
        self.assertFalse(any(q["remove"] for q in repeats))
        with self.assertRaises(ValueError):
            edl.shared_positions("8", rows[:1]*2)


if __name__ == "__main__":
    unittest.main()
