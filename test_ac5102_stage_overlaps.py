import unittest

from tools.frida_runtime_probe import audit_ac5102_stage_overlaps as p


class TestStageOverlaps(unittest.TestCase):
    def test_alignment_is_not_end_alignment_or_an_event_alias(self):
        intro, a, b = [("a", j) for j in range(3)]
        self.assertEqual(p.matching_span([intro, a, b, b], [a, b]), (1, 2))
        self.assertEqual(p.matching_span([intro, a, b], [a, b, b]), (1, 2))
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            p.matching_span([intro, a, a, b], [a, b])
        with self.assertRaisesRegex(ValueError, "shifted"):
            p.matching_span([intro, a, b], [a, intro])
        with self.assertRaisesRegex(ValueError, "new source"):
            p.matching_span([intro, a, b], [a, b, ("b", 0)])

    def test_resume_only_the_authored_source_offsets(self):
        z = dict(role="NATIVE_BODY", source="x", operation="source_over", slot="5", ticks="6",
                 parent_frames="6", runs="[[0,4,0],[4,6,2]]")
        src = {"x": dict(status="BOUND_NOT_SCHEDULED", frames="4")}
        self.assertEqual([i for k, i in p.expand([z], 6, "NATIVE_BODY", src)], [0, 1, 2, 3, 2, 3])
        for bad in ("[[0,3,0],[2,5,0]]", "[[0,4,0],[4,6,3]]", "[[0,3,0],[4,6,0]]"):
            with self.assertRaises(ValueError):
                p.expand([z | {"runs": bad}], 6, "NATIVE_BODY", src)

    def test_exact_fenceposts_and_no_assumed_carry(self):
        case = p.preparation_bounds(56, 50, 24000, 171863, 4800)
        self.assertEqual(case, dict(period=6, past=106263, extra_frames_to_eos=67,
                                    extra_whole_cycles_to_eos=12, extra_frames_to_next=64))
        case = p.preparation_bounds(56, 50, 24000, 70930, 1600)
        self.assertEqual((case["extra_frames_to_eos"], case["extra_frames_to_next"]), (4, 3))
        self.assertIsNone(p.preparation_bounds(104, 50, 32000, 185288, None)["extra_frames_to_next"])
        self.assertEqual(p.preparation_bounds(97, 91, 8000, 159621, 4800)["extra_frames_to_next"], 5)
        self.assertEqual(p.preparation_bounds(10, 4, 8000, 8000, 0)["extra_frames_to_eos"], 0)
        for args in [(10, 10, 0, 1, None), (6, 3, 9600, 50, 0), (6, 3, 0, 100, -1)]:
            with self.assertRaises(ValueError):
                p.preparation_bounds(*args)


if __name__ == "__main__":
    unittest.main()
