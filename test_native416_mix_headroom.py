import unittest

import numpy as np

from tools.frida_runtime_probe import repair_native416_mix_headroom as fix
from tools.frida_runtime_probe import audit_native416_shared_endings as review
from tools.frida_runtime_probe import build_native416_authoritative_longform_review_hub as hub


class MixTests(unittest.TestCase):
    def test_verified_parent_rounding_and_ms_components(self):
        row = dict(volume_kind_value=2, volume_bus='VOICE', start_ms=967, start_frame=29,
                   strict_no_bgm_disposition='RETAIN_VERIFIED_VOICE',
                   timing_evidence=fix.PARENT['ac4901'])
        self.assertEqual(fix.start(row, 'ac4901'), 46400)
        self.assertEqual(fix.start(dict(row, timing_evidence=fix.EVENT['ac4901'],
                                       start_ms=719, start_frame=''), 'ac4901'), 719*48)
        for bad in (dict(start_ms=966), dict(start_frame=''), dict(start_frame=-1),
                    dict(timing_evidence=fix.PARENT['ac6007']), dict(volume_bus='BGM'),
                    dict(timing_evidence='exact_gdb_child_frame_callback_frame_and_official_ogg')):
            with self.assertRaises(ValueError):
                fix.start({**row, **bad}, 'ac4901')

    def test_signed_pcm16_is_reproduced_before_calling_clipping(self):
        raw = np.array([[0, 0], [1.2, -1.2], [1, -1], [0.5, -0.75]], dtype=np.float32)
        actual = np.array([[0, 0], [32767, -32768], [32767, -32768], [16384, -24576]], dtype='<i2')
        self.assertEqual(fix.old_s16(raw, actual), (3, 2))
        actual[3, 0] -= 1
        with self.assertRaisesRegex(ValueError, "cannot be reproduced"):
            fix.old_s16(raw, actual)
        with self.assertRaisesRegex(ValueError, "format"):
            fix.old_s16(raw, actual[:2])

    def test_only_specific_transition_admits_nonzero_tail(self):
        row = dict(event='ac6007_001', request_id=1034, sound_id=4010)
        policy = dict(mode='clip_common_transition_se_at_exact_scene_presentation_boundary',
                      clipped_request_id=1034, clipped_sound_id=4010, boundary_request_id=2192,
                      boundary_sound_duration_ms=7566)
        self.assertEqual(fix.span(row, 0, 480001, 363200, policy)[0], 363200)
        for a, b in [(row, dict(policy, boundary_request_id=0)), (dict(row, request_id=999), policy),
                     (dict(row, event="ac6007_002"), policy)]:
            with self.assertRaises(ValueError):
                fix.span(a, 0, 480001, 363200, b)
        with self.assertRaises(ValueError):
            fix.span(row, -1, 480001, 363200, policy)

    def test_eos_specific_and_silent(self):
        row = dict(event='ac4901_001', request_id=1682, sound_id=8100)
        self.assertEqual(fix.span(row, 0, 192001, 192000, {}), (192000, "one_zero_eos_sample"))
        self.assertEqual(fix.span(row, 0, 192000, 192000, {}), (192000, "complete"))
        with self.assertRaises(ValueError):
            fix.span(row, 0, 192002, 192000, {})

    def test_cannot_promote_or_rebind_the_seven_repairs(self):
        if not fix.V20.exists():
            self.fail("missing v20 proposal")
        group, = [g for g in hub.read_plan(fix.V20)['groups'] if g['family'] == 'ac7002']
        old, = [g for g in hub.read_plan(fix.history.PLAN)['groups'] if g['family'] == 'ac7002']
        self.assertNotEqual(group['media'][0]['sha256'], old['media'][0]['sha256'])
        with self.assertRaises(ValueError):
            fix.check_revision(group, dict(base_plan_sha256=fix.BASE, schema=fix.SCHEMA, family="ac7002",
                                           source_evidence=old['evidence'], media=group['media'],
                                           strict_no_bgm=True, publication_approved=True))

    def test_v20_has_no_loophole_for_legacy_audio(self):
        plan = hub.read_plan(fix.V20)
        target, = [g for g in plan["groups"] if g["family"] == "ac4901"]
        target["evidence"]["kind"] = "production_verification_media"
        with self.assertRaisesRegex(hub.ReviewHubError, "missing v312"):
            hub._check_bus_screen(plan, "invented")

    def test_v19_to_v20_only_audio_scope_changes(self):
        base = hub.read_plan(fix.history.PLAN)
        plan = hub.read_plan(fix.V20)
        changed = []
        for a, b in zip(base["groups"], plan["groups"], strict=True):
            if a == b:
                continue
            self.assertIn(b["family"], fix.TARGETS)
            self.assertEqual(b["evidence"]["kind"], fix.KIND)
            for key in ("family", "title", "content_type", "event_container_count",
                        "unique_complete_presentation_count", "editorial_unit_count"):
                self.assertEqual(a.get(key), b.get(key))
            for src, dst in zip(a["media"], b["media"], strict=True):
                self.assertNotEqual(src["sha256"], dst["sha256"])
                for key in ("edition", "width", "height", "frame_count", "frame_rate", "audio_channels",
                            "video_codec", "audio_sample_rate", "audio_codec"):
                    self.assertEqual(src[key], dst[key])
                changed.append((a["family"], src["edition"]))
        self.assertEqual(len(changed), 7)
        self.assertEqual(len(plan["groups"]), 35)
        self.assertEqual(sum(len(g["media"]) for g in plan["groups"]), 79)
        self.assertEqual({f for f, e in changed}, set(fix.TARGETS))


class ComparisonTests(unittest.TestCase):
    def test_tail_starts_after_the_last_independent_layer(self):
        layers = [dict(source_name="extra", event_start_frame=0, event_end_frame_inclusive=148),
                  dict(source_name="shared_LP", event_start_frame=60, event_end_frame_inclusive=259)]
        self.assertEqual(review.terminal_layer(layers, 260), (149, "shared_LP"))
        layers[0]["event_end_frame_inclusive"] = 259
        self.assertEqual(review.terminal_layer(layers, 260), (260, "complex"))

    def test_intact_sound_past_lp_and_frame_rounding(self):
        cue = dict(bus="SE", destination_sample=15*1600, samples=217602)
        self.assertEqual(review.exclusive_sample_end([cue], 15, 1065), 137)
        with self.assertRaises(ValueError):
            review.exclusive_sample_end([cue], 15, 151)
        with self.assertRaises(ValueError):
            review.exclusive_sample_end([dict(cue, bus="BGM")], 15, 1065)

    def test_both_sides_have_margins(self):
        base = dict(clock=[("frame", i) for i in range(120)], protected=44,
                    quiet=np.ones(120, dtype=bool))
        other = dict(base, protected=39, quiet=base["quiet"].copy())
        other["quiet"][-1] = False
        self.assertEqual(review.interval(base, other), (120, 74, 3))
        self.assertEqual(review.interval(base, dict(other, protected=88)), (120, 0, 0))
        self.assertIsNone(review.interval(base, dict(other, clock=[("other",)]*120)))

    def test_anchor_survives_chains_and_underlays(self):
        def entry(i):
            return dict(unit=str(i), start=i*100, end=i*100+100, terminal="LP", protected=20,
                        audio_end=18, text_end=17, terminal_start=20, clock=[(j,) for j in range(100)],
                        quiet=np.ones(100, dtype=bool), as_underlay=i == 3)

        records = [entry(i) for i in range(4)]
        rows = review.comparisons(records, "f", {"1": 75}, list(range(100))*4)
        self.assertEqual([x["reference"] for x in rows], ["", "0", "0", "0"])
        self.assertEqual(rows[-1]["disposition"], "KEEP_PREDECESSOR_REFERENCE")
        self.assertEqual(rows[2]["disposition"], "COMPARE_NO_CUT_AUTHORITY")
        self.assertFalse(rows[2]["initial_82"])
        self.assertEqual(rows[2]["compare_frames"], 76)
        low = review.comparisons(records[:2], "f", {}, [0]*200)
        self.assertEqual(low[1]["disposition"], "INVESTIGATE_SOURCE_ONLY")


if __name__ == "__main__":
    unittest.main()
