import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_native416_caption_exits as exits
from tools.frida_runtime_probe import audit_native416_picture_pts as grid
from tools.frida_runtime_probe import audit_native416_subtitle_pixels as pixels
from tools.frida_runtime_probe import repair_ac1101_dual_stream as repair
from tools.frida_runtime_probe import verify_slot_alpha_transfer as abi
from tools.frida_runtime_probe import verify_slot_idle_sequence as idle
from tools.frida_runtime_probe import verify_native416_mux_clock as mux


class SplitTests(unittest.TestCase):
    path = "/data/app/~~abcd_-/com.universal777.magireco-123=/split_config.arm64_v8a.apk"

    def test_read_only_installed_match(self):
        with patch.object(abi.device, "adb", side_effect=[
            ("package:"+self.path+"\n").encode(), (abi.SPLIT.lower()+"  "+self.path).encode()
        ]) as adb:
            record = abi.installed()
        self.assertEqual(record["sha256"], abi.SPLIT)
        self.assertNotIn(self.path, str(record))
        self.assertEqual([x.args for x in adb.call_args_list], [
            ("shell", "pm", "path", abi.device.PKG), ("shell", "sha256sum", self.path)])

    def test_ambiguous_or_mismatched_split(self):
        base = ("package:"+self.path+"\n").encode()
        for data in (base*2, b"", base.replace(b"magireco", b"other"), base.replace(b"abcd", b";")):
            with patch.object(abi.device, "adb", return_value=data) as adb, self.assertRaises(ValueError):
                abi.installed()
            self.assertEqual(adb.call_count, 1)
        with patch.object(abi.device, "adb", side_effect=[base, b"bad  name"]), self.assertRaises(ValueError):
            abi.installed()

    def test_phase_repeats_cannot_confirm_order(self):
        rng = np.random.default_rng(31)
        first = rng.integers(0, 256, size=(100, 64, 80), dtype="u1")
        repeated = np.concatenate([first, first])
        result = idle.compare(first[::8], repeated)
        self.assertEqual(result["clear_anchors"], 13)
        self.assertEqual(result["phase_unique_positions"], [])
        self.assertEqual(result["outcome"], "INCONCLUSIVE")

    def test_only_adjacent_ties_are_local(self):
        scores = np.zeros((4, 20))
        scores[:, 6] = 1
        scores[0, 3] = scores[1, 10] = scores[2, 2] = .999
        self.assertEqual(idle.independent_anchors(scores, np.ones(4, bool))[1], [0, 3])


class PictureTests(unittest.TestCase):
    def test_every_raw_byte_unchanged(self):
        a = np.arange(256, dtype="u1")
        white = np.full((256, 3), 255, dtype="u1")
        zero = np.zeros_like(white)
        out = repair.source_over(zero, white, a)
        np.testing.assert_array_equal(out[:, 0], a)
        np.testing.assert_array_equal(repair.source_over(white, zero, a), 255-out)
        np.testing.assert_array_equal(repair.source_over(white, white, a), white)
        self.assertEqual(int(out[153, 2]), 153)
        with self.assertRaises(ValueError):
            repair.source_over(white, zero, a[:-1])

    def test_state_clock_and_tag(self):
        x = dict(element="0x70000003", host="host", source="source", blend="0", status="STRUCTURAL_KEY",
                 opacity="1.0", first="53", end="83")
        z = dict(movie_layer_tag_value_hex="0x50000003", parent_z2d="host", position=[512, 288],
                 pivot=[512, 288], layer_width=1024, layer_height=576, authored_blend_enum=0,
                 effective_renderer_state=1, start_frame=0, end_frame_inclusive=29, compiled_table_present=True)
        self.assertEqual(repair.join_layer(x, z, 53), 3)
        for diff in (dict(movie_layer_tag_value_hex="0x50000004"), dict(start_frame=1),
                     dict(end_frame_inclusive=30), dict(effective_renderer_state=3),
                     dict(compiled_table_present=False)):
            with self.assertRaises(ValueError):
                repair.join_layer(x, {**z, **diff}, 53)

    def test_ceiling_not_nearest_frame(self):
        self.assertEqual([repair.first_visible(t) for t in (0, 33, 1000, 2550, 2567, 95002)],
                         [0, 1, 30, 77, 78, 2851])

    def test_fail_closed_before_replay(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(repair, "replay") as replay:
            with self.assertRaises(ValueError):
                repair.run(Path(tmp), "verify")
            (Path(tmp)/repair.OUT).mkdir()
            with self.assertRaises(ValueError):
                repair.run(Path(tmp), "build")
            replay.assert_not_called()

    def test_last_base_frame_survives_effect_end(self):
        base = dict(event="e", first=0, end=2, role="background", identity="bg")
        over = dict(event="e", first=1, end=3, role="screen_overlay", identity="overlay")

        def fetch(row):
            v = 100 if row["identity"] == "bg" else 0
            return np.full((2, 232, 416, 3), v, "u1"), np.full((2, 232, 416), 153 if not v else 255, "u1")
        out = np.empty((4, 232, 416, 3), "u1")
        summary = repair.compose(out, [base, over], fetch, {})
        self.assertEqual(summary["hold"], 2)
        self.assertEqual(out[:, 0, 0, 0].tolist(), [100, 40, 40, 100])
        for bad in ([over, base], [dict(base, first=1, end=3)]):
            with self.assertRaises(ValueError):
                repair.compose(out, bad, fetch, {})

    def test_small_plane_without_level_conversion(self):
        a = np.full((1, 120, 208), 153, "u1")
        out = repair.canvas(a)
        self.assertEqual(out.shape, (1, 232, 416))
        self.assertTrue(np.all(out == 153))
        with self.assertRaises(ValueError):
            repair.canvas(a[:, :24])


class TimingTests(unittest.TestCase):
    def test_overlaps_are_not_all_spurious(self):
        a = dict(family="ac1101", event="ac1101_003", page=1, first=0, stop=30, start=0, end=50,
                 basis="PARENT_RUNTIME_KEY")
        b = dict(a, page=2, first=42, stop=60, start=42, end=60)
        self.assertIsNone(exits.classify(dict(a, end=42), b))
        self.assertEqual(exits.classify(dict(a, stop=44), b)["status"], "KEYS_OVERLAP_RETAIN")
        self.assertEqual(exits.classify(dict(a, first=None), b)["status"], "SEPARATE_CLOCK_RETAIN")
        pair = exits.classify(a, b)
        self.assertEqual(pair["status"], "EDIT_ONLY_OVERLAP_CHECK")
        active = {"ja": [dict(text="1", start_ms=0, end_ms=1650), dict(text="2", start_ms=1400, end_ms=2000)]}
        changes, data = exits.draft([a, b], active, [pair])
        self.assertEqual(changes, {1: 30})
        self.assertIn(b"00:00:01,000", data["ac1101_key_exit_comparison__ja.srt"])
        with self.assertRaises(ValueError):
            exits.draft([dict(a, basis="PARENT_STATIC_KEY"), b], active, [pair])

    def test_repeated_unison_preserves_multiplicity(self):
        cue = dict(start_ms=1, end_ms=31, speaker_code="iro", text="声", z2d_name="label")
        page = dict(start_ms=1, end_ms=31, text="環いろは：声")
        pool = {1: dict(page, text="梓みふゆ：声"), 2: page}
        self.assertEqual(exits.source_page(cue, 0, pool, "ac1104"), 2)
        self.assertEqual(list(pool), [1])
        with self.assertRaises(ValueError):
            exits.source_page(cue, 1, pool, "ac1104")

    def test_b_frames_and_bad_edit_list(self):
        track = dict(codec_name="h264", time_base="1/15360", nb_frames=4, width=416, height=232,
                     r_frame_rate="30/1", avg_frame_rate="30/1", duration_ts=2048)
        packets = [dict(pts=x*512, dts=(i-2)*512) for i, x in enumerate((0, 3, 1, 2))]
        self.assertTrue(grid.measure(track, packets, 4)[0]["exact"])
        changed, edges = grid.measure(dict(track, duration_ts=2043), packets, 4)
        self.assertFalse(changed["exact"])
        self.assertEqual((changed["shifted_frames"], edges), (0, []))
        packets[1]["pts"] -= 10
        shifted, edges = grid.measure(track, packets, 4)
        self.assertEqual((shifted["shifted_frames"], edges[0]["frame"]), (1, 3))
        packets[1]["pts"] = 512
        with self.assertRaises(ValueError):
            grid.measure(track, packets, 4)

    def test_no_generic_retiming(self):
        row = dict(edition="none", family="ac1103", peak_abs_ms="0.651", exact="False",
                   time_base="1/15360", ticks_per_frame="512", shifted_frames="1189")
        self.assertIn("-bsf:v", mux.options(row))
        self.assertNotIn("-bsf:v", mux.options(dict(row, shifted_frames="0")))
        for bad in (dict(edition="zh"), dict(family="ac6003"), dict(peak_abs_ms="10"), dict(exact="True")):
            with self.assertRaises(ValueError):
                mux.options({**row, **bad})

    def test_chapter_rationals_still_reject_one_tick_error(self):
        def clock(scale, shift):
            return mux.semantic_structure(dict(streams=[], chapters=[
                dict(tags={"title": "test"}, time_base=f"1/{scale}", start=0, end=scale+shift)]))
        self.assertEqual(clock(1000, 0), clock(48000, 0))
        self.assertNotEqual(clock(1000, 0), clock(48000, -1))

    def test_low_signal_not_classified_as_absent(self):
        ref = np.zeros((9, 10, 10), dtype="u1")
        burn = ref.copy()
        burn[2:7] = 200
        burn[4, 1:] = 0
        result = pixels.measure(ref, burn, [dict(start_ms=33, end_ms=200)], "ac1102", "ja")
        self.assertEqual([(x["frame"], x["status"]) for x in result], [
            (1, "ONSET_NO_SIGNAL_ONE_FRAME"), (4, "LOW_SIGNAL_REVIEW"), (6, "EXIT_RESIDUAL_ONE_FRAME")])
        with self.assertRaises(ValueError):
            pixels.measure(ref, burn[1:], [], "ac1102", "ja")
