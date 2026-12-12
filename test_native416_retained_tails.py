import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_retained_tails as audit
from tools.frida_runtime_probe import build_ac1103_exhaustive_authoritative_longform as old
from tools.frida_runtime_probe import composition_contract as contract


class TailAudit(unittest.TestCase):
    def test_endpoint_compares_all_retained_sources(self):
        row = dict(video_ms=11967, audio_end_ms=9646, text_end_ms=7400, content_end_ms=12908)
        self.assertEqual(audit.endpoint(row), 941)
        for k in ("text_end_ms", "audio_end_ms"):
            self.assertEqual(audit.endpoint(dict(row, **{k: 12908})), 0)
            with self.assertRaises(ValueError):
                audit.endpoint(dict(row, **{k: 12909}))

    def test_exact_bus_and_expected_request_multiset(self):
        table = bytes([2, 1] + [3]*552 + [0])
        voice = dict(request_id="12", start_ms=0, duration_ms=400, path="v.ogg")
        music = dict(request_id="229", start_ms=900, duration_ms=300, path="b.ogg")
        def row(item, i, kind, bus, decision):
            return dict(item, sound_id=i, volume_kind_value=kind, volume_bus=bus,
                        strict_no_bgm_disposition=decision, ogg_path=item["path"])
        a, b = row(voice, 0, 2, "VOICE", "NOT_BGM_BUS"), row(music, 554, 0, "BGM", "EXCLUDE_AS_BGM_BUS")
        original = [voice, music]
        self.assertEqual(audit.partition([b, a], original, [voice], table), b)
        for retained in (original, [], [voice, voice], [dict(voice, start_ms=1)], [dict(voice, path="alt")]):
            with self.assertRaises(ValueError):
                audit.partition([a, b], original, retained, table)
        for altered in (dict(b, volume_bus="SE"), dict(b, sound_id=-1), dict(b, sound_id=555),
                        dict(b, volume_kind_value=1)):
            with self.assertRaises(ValueError):
                audit.partition([a, altered], original, [voice], table)

    def test_aac_samples_stay_inside_the_chapter(self):
        samples = np.zeros((3*1600+384, 2), dtype="<i2")
        samples[3200:, 0] = 1
        a = audit.signal_tail(samples, 1, 2, 20)
        self.assertEqual((a["leading_zero_samples"], a["nonzero_samples"]), (640, 0))
        samples[3199, 1] = -32768
        b = audit.signal_tail(samples, 1, 2, 20)
        self.assertEqual((b["leading_zero_samples"], b["nonzero_samples"], b["max_abs_s16"]), (639, 1, 32768))
        with self.assertRaises(ValueError):
            audit.signal_tail(samples, 1, 2, 34)

    def test_repeated_sources_not_necessarily_a_repeated_composite(self):
        def layer(role, identity, length):
            return dict(role=role, identity=identity, plan_first=0, authored_first=0,
                        authored_end=length, source_frames=length)
        layers = [layer("loop_background", "a", 2), layer("loop_screen_overlay", "b", 3)]
        rows = audit.source_tail(layers, 3, 7)
        self.assertTrue(all(x["all_seen_in_first_pass"] for x in rows))
        self.assertEqual([x["combination_seen_in_first_pass"] for x in rows], [False, False, False, True])
        with self.assertRaises(ValueError):
            audit.source_tail([dict(layers[0], plan_first=1)], 3, 7)

    def test_old_endpoints_blocked_but_independent_events_unchanged(self):
        for event, ms, count in (("ac1103_013", 17987, 540), ("ac1103_006", 12908, 388)):
            with self.assertRaisesRegex(RuntimeError, "HOLD_EXCLUDED_BGM_ENDPOINT"):
                contract.require_resolved_movie_clock(dict(event=event, timeline_content_end_ms=ms,
                                                            render_frame_count=count))
            with self.assertRaisesRegex(RuntimeError, "HOLD_EXCLUDED_BGM_ENDPOINT"):
                contract.require_resolved_movie_clock(dict(event=event, timing_repair_provenance={
                    "render_frame_count_preserved_after_bgm_exclusion": True}))
        contract.require_resolved_movie_clock(dict(event="ac1103_012", timeline_content_end_ms=12908,
                                                   render_frame_count=388))
        with self.assertRaisesRegex(old.Ac1103ExhaustiveError, "HOLD_EXCLUDED_BGM_ENDPOINT"):
            old.render(None, {})
