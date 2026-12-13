import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_branch_loop_delivery as audit


def segment(j, a, size):
    return dict(segment_index=j, source_progression="increment_1", frame_count=size, event_start_frame=a,
                event_end_frame_inclusive=a+size-1, source_start_frame=0, source_end_frame_inclusive=size-1,
                scene_start_frame=5, scene_end_frame_inclusive=5+size-1)


class LoopDelivery(unittest.TestCase):
    def test_tail_can_end_partway_through_a_loop(self):
        h = dict(layer="5", cut_sha256="x", z2d_sha256="y", offset="0", active="13",
                 first_pass_end="8", end_exclusive="13", scene_loop="5", flags="[0, 3, 1]")
        n = dict(sha256="y", cut_offset="0", start="0", frames="8", cut_frames="13", loop="5",
                 fields="[0, 7, 0, 7, 0, 7, -1]", flags=h["flags"])
        expected = audit.wanted(h, n)
        self.assertEqual(expected, [0, 1, 2, 0, 1, 2, 0, 1])
        with self.assertRaises(ValueError):
            audit.wanted(h, dict(n, flags="[0, 3, 0]"))

    def test_existing_restart_must_not_be_replaced(self):
        segments = [segment(1, 5, 3), segment(2, 8, 3), segment(3, 11, 2)]
        p = dict(presentation_frames=13, layers=[dict(loop_aware_render_segments=segments)])
        plan = audit.overhang(27, p, "trim", 5, 8, 13, [0, 1, 2, 0, 1, 2, 0, 1])
        self.assertEqual(plan, ("LOOP_EMITTED_RECHECK_PTS", 0, 0))
        for change in (dict(event_start_frame=9), dict(source_start_frame=1), dict(scene_start_frame=6),
                       dict(source_progression="hold"), dict(segment_index=3)):
            with self.assertRaises(ValueError):
                audit.emitted([segments[0], dict(segments[1], **change)], 5, [0, 1, 2]*2)
        with self.assertRaises(ValueError):
            audit.emitted(segments[:2], 5, [0, 1, 2]*3)

    def test_clone_outside_parent_is_a_separate_problem(self):
        p = dict(visual_frames=176, event_global_visual_frames=181, presentation_frames=194, layers=[{}])
        args = 116, 176, 181, [i % 60 for i in range(65)]
        self.assertEqual(audit.overhang(26, p, "tpad=stop_mode=clone:stop=18,", *args),
                         ("CLONE_INSTEAD_OF_LOOP", 5, 13))
        with self.assertRaises(ValueError):
            audit.overhang(26, p, "tpad=stop_mode=clone:stop=5,", *args)

    def test_relocated_start_and_exclusive_end(self):
        chapter = dict(unit="part", old_start=999, start_frame=10, end_frame_exclusive=36)
        cue = dict(start=14*1600, end=32*1600, bus="SE", request="1689", unit="part")
        self.assertEqual(audit.sound_boundary(chapter, 19, 22, [cue], []), (["SE:1689"], []))
        self.assertEqual(audit.sound_boundary(chapter, 19, 22, [dict(cue, end=32*1600+1)], []),
                         (["SE:1689"], ["SE:1689"]))
        with self.assertRaises(ValueError):
            audit.sound_boundary(chapter, 19, 22, [dict(cue, bus="VOICE")], [])
        with self.assertRaises(ValueError):
            audit.sound_boundary(chapter, 19, 22, [cue], [dict(start=19, end=30, unit="part")])

    def test_do_not_measure_from_wrong_origin(self):
        chapter = dict(unit="part", old_start=999, start_frame=10, end_frame_exclusive=36)
        cue = dict(start=1000*1600, end=1002*1600, bus="SE", request="1689", unit="part")
        with self.assertRaises(ValueError):
            audit.sound_boundary(chapter, 19, 22, [cue], [])

    def test_luma_comparison_has_two_independent_baselines(self):
        planes = np.full((4, 2, 3), 23, np.uint8)
        ref = np.array([20, 34], np.float32).reshape(2, 1, 1)*np.ones((2, 2, 3))
        stats = audit.compare(planes, ref, [0, 1, 0])
        self.assertEqual(stats["first_frame_mae_peak"], 0)
        self.assertGreater(stats["predicted_loop_mae_mean"], 5)
        planes[1:] = ref[[0, 1, 0]]
        stats = audit.compare(planes, ref, [0, 1, 0])
        self.assertEqual(stats["predicted_loop_mae_mean"], 0)
        with self.assertRaises(ValueError):
            audit.compare(planes, ref, [0, 1, -1])
