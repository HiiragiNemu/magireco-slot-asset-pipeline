import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_final_chapter_reuse as cuts
from tools.frida_runtime_probe import audit_final_media_history as qa
from tools.frida_runtime_probe import audit_final_subtitle_windows as captions
from tools.frida_runtime_probe import report_final_media_history as report
from tools.frida_runtime_probe import build_sp_story_chapter_reviews as story
from tools.frida_runtime_probe import build_corrected_longform_review_hub as legacy
from tools.frida_runtime_probe import build_native416_authoritative_longform_review_hub as native
from tools.frida_runtime_probe import final_media_reuse_gate as gate


class HistoryTests(unittest.TestCase):
    def test_historical_receipt_cannot_reapprove_known_bad_hash(self):
        p14 = "0B51784AA891C3AA332A75AA12A81CE75CB6E985F60E23216057D8104A33505F"
        row = dict(owner_approved="True", family="ac5301", sha256=p14.lower())
        self.assertEqual(gate.reason(p14), "P14_DUPLICATE_HOLD")
        self.assertEqual(legacy.classify(row, {})[0], "WITHDRAWN")
        self.assertEqual(legacy.classify(dict(row, sha256="F"*64), {})[0], "APPROVED")
        self.assertEqual(len(gate.holds()), 106)
        for digest, reason in gate.holds().items():
            plan = {"groups": [{"family": "ac0000", "media": [{"sha256": digest}]}]}
            with self.assertRaisesRegex(native.ReviewHubError, reason):
                native._check_bus_screen(plan, "unrelated")

    def test_historical_registry_fails_closed_on_partial_records(self):
        with self.assertRaisesRegex(ValueError, "registry drift"):
            gate.validate({"source_media_csv_sha256": gate.SOURCE, "holds": {}})

    def test_music_cannot_fall_through_to_se_or_subtitle_voice(self):
        self.assertEqual({v[0] for v in story.KNOWN_MUSIC.values()}, qa.IDS)
        for req, (sid, digest) in story.KNOWN_MUSIC.items():
            self.assertIn(req, story.FORBIDDEN_AUDIO_REQUESTS)
            for changed in (dict(request_id=int(req)), dict(request_id=" 00"+req), dict(sound_id=sid),
                            dict(path=rf"D:\old\snd_{sid:05d}_bank50_ogg_1.ogg"),
                            dict(ogg_name=f"snd_{sid:05d}_bank50_ogg_1.ogg")):
                with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "forbidden BGM"):
                    row = dict(source="event_audio_component", request_id="999")
                    row.update(changed)
                    story.scene_audio_role(row, {req, "999"})
            with self.assertRaisesRegex(ValueError, "forbidden BGM"):
                story.reject_known_music({"ogg_name": "renamed.ogg"}, digest.lower())

    def test_not_a_range_or_bank_number_rule(self):
        self.assertNotIn("230", story.KNOWN_MUSIC)
        story.reject_known_music({"sound_id": 555, "ogg_name": "snd_00555_bank50_other.ogg"})
        self.assertEqual(story.scene_audio_role(dict(source="event_audio_component",
                                                    request_id="1686", sound_id=8150)), "scene_se")

    def test_repeat_rejects_holds_and_short_or_overlapping_matches(self):
        self.assertEqual(qa.repeat_windows([0]*100), [])
        self.assertEqual(qa.repeat_windows(list(range(29))*2), [])
        self.assertEqual(qa.repeat_windows(list(range(20))*2+[0]*5), [])
        self.assertEqual(qa.repeat_windows(list(range(45))+[500]+list(range(45))), [[0, 46, 45]])

    def test_video_clock_uses_pts_not_decode_order(self):
        packets = [dict(pts=x, duration=512) for x in [0, 1024, 512]]
        self.assertEqual(qa.video_clock({"time_base": "1/15360"}, packets),
                         dict(frames=3, pts_errors=0, duration_errors=0))
        packets[-1].update(pts=511, duration=513)
        self.assertEqual(qa.video_clock({"time_base": "1/15360"}, packets),
                         dict(frames=3, pts_errors=1, duration_errors=1))

    def test_evidence_qualified_duplicates_not_shared_picture_or_silence(self):
        cues = [(100, 800, "台词"), (1100, 1800, "台词")]
        first = dict(start=0, end=30, event="a", visual="x", unbound=[], layers=[(1, 2)], visual_status="rehash_pass")
        second = dict(first, start=30, end=60, event="b")
        signal = np.ones((96000, 2))

        def classify(other, subs=cues, pcm=signal):
            return next(report.compare_events([first, other], subs, pcm, "h"))["finding"]

        self.assertEqual(classify(second), "DUPLICATE_COMPLETE_PRESENTATION")
        for override in (dict(unbound=["7"]), dict(layers=[(1, 3)]), dict(visual_status="missing")):
            self.assertEqual(classify(dict(second, **override)), "SHARED_PICTURE_RECHECK_AUDIO")
        self.assertNotEqual(classify(second, cues[:1]), "DUPLICATE_COMPLETE_PRESENTATION")
        self.assertNotEqual(classify(second, pcm=signal*0), "DUPLICATE_COMPLETE_PRESENTATION")
        self.assertEqual(report.score(signal, signal*0), "one_silent")

    def test_quarantine_precedes_technical_result_and_historical_receipt(self):
        data = dict(references={"551": {"score": .98}}, repeats=[], clock=None)
        self.assertEqual(report.historical_status(data, True, True, True), "QUARANTINE")
        self.assertEqual(report.historical_status(data, True, False, False), "FAIL_STRICT_NO_BGM")
        self.assertEqual(report.historical_status(data, False, False, False), "HOLD_BGM_REFERENCE_MATCH")
        data.update(references={})
        self.assertEqual(report.historical_status(data, False, False, False), "NO_SIGNAL_IN_TESTED_CHECKS")

    def test_edition_identity_and_exact_pcm_required(self):
        rows = {e: dict(family="ac9000", edition=e, frame_count="30", audio_profile="no_bgm")
                for e in ("ja", "none", "zh")}
        mock = dict(width=416, height=232, fps="30/1", codec="h264", audio_codec="aac", channels=2,
                    rate=48000, frames=30, decoded=30, declared=30, peak=.5, pcm_sha256="same")
        results = {e: dict(mock, video_sha256=e) for e in rows}
        self.assertIn("ac9000", report.current_checks(rows, results))
        for change in (dict(pcm_sha256="different"), dict(video_sha256="ja"), dict(peak=0),
                       dict(decoded=29), dict(width=512)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                report.current_checks(rows, {**results, "zh": dict(results["zh"], **change)})
        with self.assertRaises(ValueError):
            report.current_checks({"zh": rows["zh"]}, results)
        with self.assertRaises(ValueError):
            report.current_checks({"none": dict(rows["none"], family="ac6004")}, results)

    def test_rehashed_hardlinks_and_independent_copies(self):
        with TemporaryDirectory() as td:
            p, link, other = [Path(td)/n for n in ("a.mp4", "b.mp4", "c.mp4")]
            p.write_bytes(b"a")
            link.hardlink_to(p)
            other.write_bytes(b"a")
            records = {qa.sha(b"a"): [("source", 1, path, {}) for path in (p, link, other)]}
            self.assertEqual(qa.verify_paths(records), (3, 2))
            other.write_bytes(b"b")
            with self.assertRaisesRegex(ValueError, "SHA mismatch"):
                qa.verify_paths(records)

    def test_cache_record_binds_digest_and_result(self):
        line = qa.cache_record("1"*64, dict(frames=120))
        digest, _, raw = json.loads(line)
        self.assertEqual(line, qa.cache_record(digest, json.loads(raw)))
        self.assertNotEqual(line, qa.cache_record("2"*64, json.loads(raw)))
        self.assertNotEqual(line, qa.cache_record(digest, dict(frames=121)))

    def test_report_no_overwrite(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            report.save(root, {"file": b"abc"})
            report.save(root, {"file": b"abc"})
            with self.assertRaises(ValueError):
                report.save(root, {"additional": b"f", "file": b"changed"})
            self.assertFalse((root / "additional").exists())
            self.assertEqual((root / "file").read_bytes(), b"abc")

    def test_cuts_must_be_contiguous_nonempty_and_complete(self):
        cuts.validate_spans([(0, 3, "a"), (3, 4, "b")], 4)
        for v in ([], [(0, 4, "")], [(0, 3, "a")], [(0, 2, "a"), (1, 4, "b")],
                  [(0, 2, "a"), (3, 4, "b")], [(0, 0, "a"), (0, 4, "b")]):
            with self.assertRaises(ValueError):
                cuts.validate_spans(v, 4)

    def test_tail_stops_at_different_layer_or_unbound_frame(self):
        a = [("intro",), ("a",), ("b",), ("c",)]
        self.assertEqual(cuts.suffix(a, [("other",), *a[1:]]), 3)
        self.assertEqual(cuts.suffix(a, [("b",), ("overlay", "c")]), 0)
        self.assertEqual(cuts.suffix([*a, ()], [*a, ()]), 0)
        self.assertEqual(cuts.suffix(a, a[2:]), 2)

    def test_silent_intersection_does_not_discard_or_consume_aac_edge_samples(self):
        a = np.ones(90, dtype=bool)
        b = np.ones(70, dtype=bool)
        a[-1] = False
        b[:10] = False
        self.assertEqual(cuts.shared_quiet_window(a, b, 70), (10, 69))
        self.assertIsNone(cuts.shared_quiet_window(a, b, 30))
        self.assertIsNone(cuts.shared_quiet_window(a, b, 0))
        b[39] = False
        self.assertIsNone(cuts.shared_quiet_window(a, b, 70))

    def test_exact_layer_clock_includes_source_offset_alpha_identity_and_predecessor(self):
        with TemporaryDirectory() as td:
            p = Path(td)/"source"
            p.write_bytes(b"picture-with-alpha")
            src = dict(path=str(p), sha256=qa.file_sha256(p), frame_count=4)
            seg = dict(event_start_frame=0, event_end_frame_inclusive=2, source_start_frame=0,
                       source_progression="increment_1")
            layer = dict(source=src, output_rect_xywh=[0, 0, 416, 232], virtual_layer_rect_ltrb=[],
                         physical_viewport_crop_ltrb=[], authored_blend_enum=0, effective_renderer_state=1,
                         renderer_contract={}, loop_aware_render_segments=[seg])

            def clock(x, under=""):
                return cuts.picture_clock([x], 3, {}, under)

            base = clock(layer)
            self.assertEqual(cuts.suffix(base, clock(layer)), 3)
            self.assertEqual(cuts.suffix(base, clock(layer, "underlay")), 0)
            self.assertEqual(cuts.suffix(base, clock(dict(layer, effective_renderer_state=2))), 0)
            seg.update(source_start_frame=1)
            self.assertEqual(cuts.suffix(base, clock(layer)), 0)
            seg.update(source_start_frame=2)
            with self.assertRaisesRegex(ValueError, "bad layer schedule"):
                clock(layer)


class FinishedSubtitleTests(unittest.TestCase):
    def test_projection_rebases_preserves_centiseconds_and_clips_at_end(self):
        self.assertEqual(captions.ass_time("0:01:02.34"), 62340)
        cues = [(0, 200, "previous"), (1000, 1800, "inside"), (1600, 2000, "next")]
        self.assertEqual(list(captions.cue_ranges(cues, 100, 30, 48)), [(100, 118, "inside")])

    def test_schedule_detects_missing_signal_and_shifted_editions(self):
        plane = np.zeros((50, 3), dtype=int)
        plane[5:35] = 50
        schedule = {"f": {"ja": [(5, 35, "A")], "zh": [(5, 35, "B")]}}
        cues, overlaps = captions.inspect_schedule(schedule, {"f": plane})
        self.assertEqual(cues[0]["status"], "SIGNAL")
        self.assertEqual(overlaps, [])
        plane[20, 1] = 0
        self.assertEqual(captions.inspect_schedule(schedule, {"f": plane})[0][0]["status"], "RECHECK")
        plane[48, 2] = 30
        with self.assertRaisesRegex(ValueError, "unexpected"):
            captions.inspect_schedule(schedule, {"f": plane})
        schedule["f"]["zh"] = [(6, 35, "B")]
        with self.assertRaisesRegex(ValueError, "edition window drift"):
            captions.inspect_schedule(schedule, {"f": plane})

    def test_overlap_is_recorded_without_pretending_to_detect_obscured_text(self):
        schedule = {"f": {lang: [(5, 25, "A"), (17, 35, "B")] for lang in ("ja", "zh")}}
        plane = np.zeros((50, 3), dtype=int)
        plane[5:35] = 10
        _, overlaps = captions.inspect_schedule(schedule, {"f": plane})
        self.assertEqual([o["frames"] for o in overlaps], [8])
        self.assertIn("NOT_PROOF", overlaps[0]["basis"])

    def test_review_intervals_keep_witness_and_both_edges(self):
        plane = np.zeros((150, 3), dtype=int)
        plane[50] = 20
        tails = [dict(family="f", earlier_start_frame=i, later_start_frame=i+50,
                      silent_caption_free_frames=50) for i in (0, 50)]
        first, second = captions.safe_windows(tails, {"f": plane})
        self.assertEqual(first["edition_difference_frames"], 1)
        self.assertEqual(first["remaining_nonchained_frames"], 46)
        self.assertEqual(first["earlier_keep"], "2:48")
        self.assertEqual(first["later_review"], "52:98")
        self.assertEqual(second["remaining_nonchained_frames"], 0)
        plane[25, 1] = 10
        self.assertFalse(captions.safe_windows(tails[:1], {"f": plane})[0]["later_review"])


if __name__ == "__main__":
    unittest.main()
