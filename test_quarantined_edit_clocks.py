import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_native416_overlay_channels as overlay
from tools.frida_runtime_probe import repair_quarantined_edit_clocks as repair
from tools.frida_runtime_probe import render_event_manifest as renderer


class QuarantineClockTests(unittest.TestCase):
    def test_capture_has_distinct_caption_and_voice_start(self):
        d = dict(event="test", event_code_hex="0x40",
                 audio=[dict(request_id="123", start_ms=329, ogg_name="snd.ogg")],
                 subtitles=[dict(start_ms=287, end_ms=3395, text="line", voice_start_ms=329,
                                 voice_request_id="123", evidence="runtime")])
        capture = dict(event="test", code_hex="40",
                       sound_assets=[dict(request_id="123", relative_ms=329, ogg_name="snd.ogg")],
                       subtitles=[dict(start_ms=287, end_ms=3395, text="line", voice_start_ms=329,
                                       ogg_path="legacy/snd.ogg", mapping_basis="runtime")])
        repair.confirm_capture(d, capture)
        for change in [dict(event="different"), dict(sound_assets=[]), dict(subtitles=[])]:
            with self.assertRaises(ValueError):
                repair.confirm_capture(d, dict(capture, **change))
        d["subtitles"][0]["start_ms"] = 329
        with self.assertRaisesRegex(ValueError, "caption"):
            repair.confirm_capture(d, capture)

    def test_parent_not_child_duration(self):
        x = dict(voice_request_id="5843", event_global_start_frame=29, event_global_end_frame_exclusive=138,
                 event_global_start_resolved=True, timing_scope="event_global_exact_parent_scene_and_motion_key",
                 z2d_name="cap6003_mb_mif_007")
        host = dict(role="primary", host=x["z2d_name"], start="29", cut_offset="0",
                    fields="[29,137,29,58,29,58,-1]")
        key = dict(request_id="5843", z2d_name=x["z2d_name"], event_global_start_frame=29,
                   event_global_end_frame_exclusive=138)
        self.assertEqual(repair.parent_window(x, host, key), (29, 138))
        for changes in [dict(event_global_start_frame=0), dict(event_global_end_frame_exclusive=59),
                        dict(timing_scope="child"), dict(event_global_start_resolved=False),
                        dict(voice_request_id="5844")]:
            with self.assertRaises(ValueError):
                repair.parent_window(dict(x, **changes), host, key)

    def test_text_only_identity_and_translation(self):
        for (k, name), (ja, zh) in repair.DRAFT.items():
            x = dict(in_both_srt="False", event=k, request="", host=name, kind="GRAPHICAL_CONTINUATION", text=ja)
            self.assertEqual(repair.recover_text(x, {}), dict(ja=ja, zh=zh))
            for change in [dict(event="ac6004_006"), dict(request="3250"), dict(text=ja+"？")]:
                with self.assertRaises(ValueError):
                    repair.recover_text(dict(x, **change), {})

    def test_match_once_even_if_unsorted(self):
        row = dict(in_both_srt="True", text="ぐっ", start_ms="62600", end_ms="63600")
        cues = {lang: [dict(start_ms=64800, end_ms=67167, text="…"),
                       dict(start_ms=62601, end_ms=63600, text=text)]
                for lang, text in [("ja", "七海やちよ：ぐっ"), ("zh", "七海八千代：呃！")]}
        self.assertEqual(repair.recover_text(row, cues)["zh"], "七海八千代：呃！")
        with self.assertRaises(ValueError):
            repair.recover_text(row, cues)

    def test_audio_keeps_runtime_not_nearest_frame(self):
        t = dict(event="ac6003_005", start_sample=0, end_sample=232000)
        row = dict(event=t["event"], role="VOICE", request="5841", source_start_ms="329",
                   sound_clock="RUNTIME", static_frame="8", edited_sample="15792")
        pcm = np.ones((100, 2))
        self.assertEqual(repair.sound_window(t, row, pcm), (15792, 100))
        for change in [dict(role="BGM"), dict(sound_clock="UNKNOWN"), dict(sound_clock="STRUCTURAL"),
                       dict(event="ac6003_006"), dict(edited_sample="0")]:
            with self.assertRaises(ValueError):
                repair.sound_window(t, dict(row, **change), pcm)
        row.update(sound_clock="STRUCTURAL", source_start_ms="967", edited_sample="46416", static_frame="29")
        self.assertEqual(repair.sound_window(t, row, pcm), (46400, 100))

    def test_only_two_zero_samples_on_bound_source(self):
        t = dict(event="ac6003_010", start_sample=1000, end_sample=1100)
        row = dict(event=t["event"], role="SE", request="2144", source_start_ms="0", sound_clock="STRUCTURAL",
                   static_frame="0", edited_sample="1000")
        pcm = np.zeros((102, 2))
        self.assertEqual(repair.sound_window(t, row, pcm), (1000, 100))
        for change in [dict(request="2156"), dict(role="VOICE")]:
            with self.assertRaises(ValueError):
                repair.sound_window(t, dict(row, **change), pcm)
        pcm[-1, 1] = .000001
        with self.assertRaises(ValueError):
            repair.sound_window(t, row, pcm)

    def test_refuse_overwrite_or_partial_publication(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            dest = root/repair.OUT
            with patch.object(repair, "report", side_effect=RuntimeError("failed QA")):
                with self.assertRaises(RuntimeError):
                    repair.run(root, "build")
            self.assertFalse(list(root.iterdir()))
            dest.mkdir()
            with self.assertRaises(ValueError):
                repair.run(root, "build")
            with self.assertRaises(ValueError):
                repair.run(root, "publish")


class OverlayTests(unittest.TestCase):
    def test_reject_known_color_aliases_only_on_legacy_overlay_path(self):
        for digest, name in renderer.LOST_ALPHA_COLOR_TRACKS.items():
            row = dict(dgm_name="renamed", role="screen_overlay")
            clip = dict(dgm_name="renamed", source_sha256=digest.lower())
            m = dict(video_composition_model="timed_full_frame_layers",
                     composition_plan=dict(clips=[row]), clips=[clip])
            for role in ("screen_overlay", "loop_screen_overlay"):
                row["role"] = role
                with self.assertRaisesRegex(RuntimeError, name):
                    renderer.reject_lost_alpha_overlays(m)
            row["role"] = "background"
            renderer.reject_lost_alpha_overlays(m)
            row.update(role="screen_overlay", dgm_name=name)
            clip.update(dgm_name=name, source_sha256="A"*64)
            renderer.reject_lost_alpha_overlays(m)

    def test_timed_malformed_plan(self):
        for bad in ("string", {"clips": 4}):
            with self.assertRaises(RuntimeError):
                renderer.reject_lost_alpha_overlays(dict(video_composition_model="timed_full_frame_layers",
                                                        composition_plan=bad))

    def test_mask_needs_all_channels_and_original_alpha(self):
        rgb = np.array([[[[54, 1, 1], [1, 55, 1], [0, 0, 0]]]], dtype=np.uint8)
        a = np.array([[[200, 255, 199]]], dtype=np.uint8)
        mask = overlay.picture_mask(rgb, a)
        self.assertEqual(mask.tolist(), [[[True, False, False]]])
        self.assertEqual(overlay.compare_dark_pixels(a, mask),
                         dict(mask_samples=1, mask_min=200, bright_samples=1, bright_frames=1))
        with self.assertRaises(ValueError):
            overlay.picture_mask(rgb, a[0])
        with self.assertRaises(ValueError):
            overlay.compare_dark_pixels(a, a)

    def test_no_dark_samples_inconclusive(self):
        a = np.zeros((2, 2, 2), np.uint8)
        result = overlay.compare_dark_pixels(a, a > 0)
        self.assertEqual(result["mask_min"], "")
        self.assertEqual(result["bright_frames"], 0)

    def test_missing_scope_is_not_policy(self):
        h = dict(event="ac1104_003", family="ac1104", overlay="")
        self.assertEqual(overlay.classify(None, {}, h, {}), "NO_EXPLICIT_DECISION_IN_EDIT")
        with self.assertRaises(ValueError):
            overlay.classify(None, {}, dict(h, overlay="visible"), {})
        with self.assertRaises(ValueError):
            overlay.classify(None, {}, dict(h, family="unknown"), {})
