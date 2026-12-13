import unittest

from tools.frida_runtime_probe import audit_native416_button_states as buttons


class ButtonStatesTests(unittest.TestCase):
    def test_clip_first_then_project_without_rounding(self):
        crop = [128, 0, 1152, 576]
        clip, src, result = buttons.intersect([0, 107, 1280, 827], crop, [512, 288])
        self.assertEqual(clip, [128, 107, 1152, 576])
        self.assertEqual(src, ["256/5", "0", "2304/5", "938/5"])
        self.assertEqual(result, ["0", "3103/72", "416", "232"])
        _, src, result = buttons.intersect([0, 0, 1280, 1024], crop, [512, 416])
        self.assertEqual(src, ["256/5", "0", "2304/5", "234"])
        self.assertEqual(result, ["0", "0", "416", "232"])
        with self.assertRaises(ValueError):
            buttons.intersect([0, 0, 128, 500], crop, [512, 288])

    def test_predecessor_is_from_route_not_editorial_neighbor(self):
        event = buttons.B
        key = event+"@A"
        seq = dict(event_sequence=["A", event], canonical_route_state_sequence=["A", key], route_index=12)
        routes = dict(canonicalization=[dict(event=e, canonical_event=e) for e in ["A", event]], routes=[seq])
        states = {"A": {}, key: {"underlay_unit_id": "A"}}
        self.assertEqual(buttons.route_positions(routes, states, {event})[0]["underlay"], "A")
        for bad in ({"A": {}, key: {"underlay_unit_id": "B"}}, {**states, "B": {}}):
            with self.assertRaises(ValueError):
                buttons.route_positions(routes, bad, {event})

    def test_final_frame_uses_loop_twelve_not_last_packet(self):
        movie = dict(source_name="tail", effective_renderer_state=1, virtual_layer_rect_ltrb=[1, 2, 3, 4],
                     physical_viewport_crop_ltrb=[1, 2, 3, 4], source=dict(sha256="ABC", frame_count=50),
                     loop_aware_render_segments=[dict(event_start_frame=130, event_end_frame_inclusive=141,
                                                      source_progression="increment_1", source_name="tail",
                                                      source_start_frame=0, source_end_frame_inclusive=11)])
        part = dict(presentation_frames=142, layers=[movie])
        self.assertEqual(buttons.end_state(part), ("ABC", 11))
        with self.assertRaises(ValueError):
            buttons.end_state(dict(part, layers=[movie, movie]))
        with self.assertRaises(ValueError):
            buttons.end_state(dict(part, presentation_frames=143))

    def test_button_schedule_does_not_extend_to_caption_tail(self):
        seg = {"segment_index": 0}
        part = dict(event=buttons.B, presentation_frames=142, layers=[dict(loop_aware_render_segments=[seg])])
        schedule = dict(render_segments=[seg], motion_mode=3, active_event_start_frame=0,
                        active_event_end_frame_inclusive=83, loop_extension_frames=0, scene_loop_frame=36)
        loops = {buttons.B: dict(presentation_frame_count=142, parent_z2d_schedules_in_gfdirection_order=[schedule])}
        buttons.confirm_schedule(part, loops)
        schedule["active_event_end_frame_inclusive"] = 141
        with self.assertRaises(ValueError):
            buttons.confirm_schedule(part, loops)

    def test_only_alias_buttons_removed(self):
        a, b = (buttons.B+"@"+key for key in ("A", "B"))
        states = [dict(unit=a, representative=a, source_signature="abc", classification="KEEP_STATE"),
                  dict(unit=b, representative=a, source_signature="abc", classification="MODEL_ALIAS")]
        chapters = [dict(unit_id=k, event=k.split("@")[0], start_frame=i*142, end_frame_exclusive=i*142+142)
                    for i, k in enumerate(("A", "B", a, b, "out"))]
        route = dict(unit=b, underlay="B")
        timeline = buttons.edit_plan(chapters, states, [route])
        self.assertEqual([t["unit"] for t in timeline], ["A", "B", a, "out"])
        self.assertEqual(route["proposed_button"], a)
        self.assertEqual(timeline[-1]["proposed_end"], 568)
        with self.assertRaises(ValueError):
            buttons.edit_plan(chapters, states, [dict(route, underlay="missing")])
        with self.assertRaises(ValueError):
            buttons.edit_plan(chapters, [states[0], dict(states[1], unit="B", representative="A")], [])

    def test_crossing_audio_and_text_fail_closed(self):
        routes = [dict(route_index=i, event_sequence=["a", "b"], canonical_route_state_sequence=["a", "b"])
                  for i in range(162)]
        timeline = [dict(unit="a", old_end=4, proposed_end=4), dict(unit="b", old_start=1850, proposed_start=4)]
        _, joins = buttons.verify_all_routes(routes, [], timeline, [], [])
        self.assertEqual(len(joins), 1)
        with self.assertRaisesRegex(ValueError, "audio crosses"):
            buttons.verify_all_routes(routes, [], timeline, [dict(destination_sample=6399, samples=2)], [])
        with self.assertRaisesRegex(ValueError, "caption crosses"):
            buttons.verify_all_routes(routes, [], timeline, [], [dict(family="ac4901", new_start=1849, new_end=1851)])
