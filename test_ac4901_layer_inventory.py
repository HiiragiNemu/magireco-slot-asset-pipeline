import unittest
from copy import deepcopy

from tools.frida_runtime_probe import audit_ac4901_layer_inventory as audit


class LayerInventoryTests(unittest.TestCase):
    def setUp(self):
        self.host = dict(fields="[0, 1, 0, 1, 0, 1, -1]", flags="[0, 3, 1]", cut="a", loop=1, start=0, frames=2)
        layer = dict(scene="e", cut="a", parent_z2d="z", source_name="movie",
                     source=dict(global_index=5, frame_count=2), effective_renderer_state=1,
                     authored_event_start_frame=0, virtual_layer_rect_ltrb=[128, 0, 1152, 576])
        self.scene = dict(event="e", presentation_frame_count=3)
        self.scene[audit.bc.VISIBLE] = [layer]
        self.segment = dict(segment_index=0, projection_key="e|a|z|movie", source_name="movie",
                            event_start_frame=0, event_end_frame_inclusive=1, frame_count=2,
                            scene_start_frame=0, scene_end_frame_inclusive=1,
                            source_start_frame=0, source_end_frame_inclusive=1, source_progression="increment_1")
        self.restart = dict(self.segment, segment_index=1, frame_count=1, scene_start_frame=1,
                            event_start_frame=2, event_end_frame_inclusive=2, source_start_frame=1)
        self.parent = dict(event="e", cut="a", scene="e", parent_z2d="z", motion_key_raw_flags=[0, 3, 1],
                           motion_key_raw_floats=[0, 1, 0, 1, 0, 1, -1], scene_loop_frame=1,
                           scene_end_frame_inclusive=1, active_event_start_frame=0, active_event_end_frame_inclusive=2,
                           scheduled_movie_frame_occurrences=3, render_segments=[self.segment, self.restart])
        self.clock = dict(event="e", presentation_frame_count=3, movie_parent_schedule_count=1,
                          scheduled_movie_frame_occurrences=3, parent_z2d_schedules_in_gfdirection_order=[self.parent])

    def expand(self):
        return audit.expand(self.scene, self.clock, {"z": self.host})

    def test_repeat_uses_source_ordinal_not_elapsed(self):
        frames, layers = self.expand()
        self.assertEqual([x[0][:2] for x in frames], [(5, 0), (5, 1), (5, 1)])
        self.assertEqual(layers[0]["loop_aware_render_segments"], [self.segment, self.restart])

    def test_corrupt_boundary_and_unrelated_sidecar(self):
        for field, value in (("event_start_frame", 1), ("segment_index", 0),
                             ("projection_key", "e|a|other|movie"), ("frame_count", 0),
                             ("source_progression", "hold")):
            self.parent["render_segments"][1] = dict(self.restart, **{field: value})
            with self.assertRaises(ValueError):
                self.expand()

    def test_wrong_motion_or_missing_binding(self):
        for k, v in (("flags", "[0, 3, 0]"), ("start", 1), ("frames", 3)):
            with self.assertRaises(ValueError):
                audit.expand(self.scene, self.clock, {"z": dict(self.host, **{k: v})})
        with self.assertRaises(ValueError):
            audit.expand(self.scene, self.clock, {})

    def test_out_of_range_reject_even_if_duration_is_equal(self):
        self.restart.update(source_start_frame=2, source_end_frame_inclusive=2)
        with self.assertRaises(ValueError):
            self.expand()

    def test_does_not_infer_film_from_enclosing_clock(self):
        self.scene["presentation_frame_count"] = self.clock["presentation_frame_count"] = 4
        self.assertEqual(self.expand()[0][-1], [])
        original = deepcopy(self.clock)
        self.parent["active_event_end_frame_inclusive"] = 3
        with self.assertRaises(ValueError):
            self.expand()
        self.assertNotEqual(self.clock, original)


if __name__ == "__main__":
    unittest.main()
