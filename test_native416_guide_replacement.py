import unittest

from tools.frida_runtime_probe import audit_native416_guide_replacement as audit


class GuideHandoff(unittest.TestCase):
    def test_stop_dispatch_uses_current_sound_id(self):
        pauses = {k for k in range(-1, 3000) if audit.stop_policy(k) == "MODE_DEPENDENT_PAUSE"}
        self.assertEqual(pauses, {754, 759, 763, 768})
        self.assertEqual(audit.stop_policy(2804), "DIRECT_CSL_STOP")

    def test_priority_group_and_sound_slot_must_agree(self):
        def play(req, ms):
            return (3, 0, 1, ms, 0, 1) + (0,)*12 + (2, 0, req, req, 0, 0)
        data = [(2, 0, 2, 0), play(797, 0), play(416, 972), play(796, 350)]
        slots = {2804: (0, 0, 4), 1002: (0, 0, 4)}
        ids = {797: 2804, 416: 1002}
        self.assertEqual(audit.playback_pair(data, slots, ids)["normal_due_tick"], 59)
        for word, value in ((0, 0x10003), (1, 1), (2, 0x40000001), (4, 2), (18, 0x102), (21, 415)):
            bad = list(data)
            changed = list(data[2])
            changed[word] = value
            bad[2] = tuple(changed)
            with self.assertRaises(ValueError):
                audit.playback_pair(bad, slots, ids)
        with self.assertRaises(ValueError):
            audit.playback_pair(data, slots | {1002: (0, 0, 3)}, ids)

    def test_window_excludes_foreign_stem_even_one_sample(self):
        cut = dict(frame=1, sample_start=48800, sample_end_exclusive=72800, second="415", event="x", voice="")
        def stem(req, i, j, event="x"):
            return dict(event=event, request=req, sample=str(i), stop=str(j), bus="SE")
        tracks = [stem("795", 0, 1329, "w"), stem("797", 1600, 80000),
                  stem("796", 18400, 80000), stem("415", 48256, 80000)]
        self.assertEqual(audit.projection_window(cut, tracks)["stems_in_window"], 3)
        for start, stop in ((48799, 48801), (72799, 72801)):
            with self.assertRaises(ValueError):
                audit.projection_window(cut, tracks+[stem("q", start, stop, "prev")])

    def test_event_tag_alone_is_not_identity(self):
        data = [dict(kind="hooks_installed"), dict(kind="forced_event_context_started",
                request=dict(label="ac0912_104", code_hex="0x1")),
                dict(kind="scene_request_executed", request=dict(label="ac0912_104", code_hex="0x1"))]
        with self.assertRaisesRegex(ValueError, "different event"):
            audit.log_calls(data, "screens", "rB/jZYis", [])
