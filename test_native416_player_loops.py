import argparse
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from tools.frida_runtime_probe import audit_native416_player_loops as loops
from tools.frida_runtime_probe import build_ac1104_exhaustive_authoritative_longform as legacy
from tools.frida_runtime_probe import build_audio_base_masters as masters
from tools.frida_runtime_probe import composition_contract as contract
from tools.frida_runtime_probe import render_event_manifest as renderer


def case(start=0, n=144, loop=121, length=260):
    end = start+n-1
    fields = [start, end, start, end, start, end, -1]
    flags = [0, 3 if loop else 2, 1]
    row = dict(start=start, loop=loop, frames=n, cut_frames=length, key_offset=4,
               fields=json.dumps(fields), flags=json.dumps(flags), status="STRUCTURAL_KEY")
    return row, struct.pack("<I7f4B", 1, *fields, *flags, 0)


class LoopEvidence(unittest.TestCase):
    def test_outer_clock_repeats_only_after_first_pass(self):
        ticks = loops.parent_frames(*case())
        self.assertEqual(ticks[:144], list(range(144)))
        self.assertEqual(ticks[144:], list(range(121, 144))*5 + [121])
        self.assertEqual(loops.parent_frames(*case(1, 4, 0, 7)), [None, 0, 1, 2, 3, 0, 1])
        self.assertEqual(loops.parent_frames(*case(2, 4, 2, 8)), [None, None, 0, 1, 2, 3, 2, 3])

    def test_key_must_match_packed_bytes(self):
        row, cut = case()
        for bad in (cut[:-1], cut[:-2]+b"\x00\x00", cut[:-3]+b"\x01\x01\x00", b"\x02"+cut[1:]):
            with self.assertRaises(ValueError):
                loops.parent_frames(row, bad)
        for bad in (dict(row, status="NO_KEY"), dict(row, loop=144), dict(row, start=5)):
            with self.assertRaises(ValueError):
                loops.parent_frames(bad, cut)

    def test_never_fold_a_request_past_eof(self):
        site = dict(event="ac1104_016", source_frames=5, first=121, end=144, host="revival",
                    identity="main:2604", source="movie")
        plan = dict(start_ms=4033, role="background")
        result = loops.compare(site, loops.parent_frames(*case()), plan, 261, {"movie": 261}, 5)
        self.assertEqual((result["compared"], result["requests"], result["post_first_pass_requests"]),
                         (260, 139, 116))
        self.assertEqual((result["undecided_eof"], result["request_differences"]), (108, 21))
        self.assertEqual(result["first_difference"], 144)
        for bad in (dict(site, event="other"), dict(site, identity="main:2603")):
            with self.assertRaises(ValueError):
                loops.compare(bad, [], plan, 261, {"movie": 261}, 5)

    def test_overlay_ends_and_background_holds_are_separate(self):
        for role, expected in (("screen_overlay", None), ("loop_screen_overlay", 0),
                               ("background", 4), ("loop_background", 0)):
            self.assertIsNone(loops.edit_tick(9, 10, 20, 5, role))
            self.assertEqual(loops.edit_tick(15, 10, 20, 5, role), expected)
            self.assertIsNone(loops.edit_tick(20, 10, 20, 5, role))
        with self.assertRaises(ValueError):
            loops.edit_tick(0, 10, 20, 5, "loop_unknown")

    def test_unbound_input_does_not_enter_elf_parser(self):
        with self.assertRaisesRegex(ValueError, "different module"):
            loops.native(b"not the target", "0"*64, "module", {}, {}, {})


class PhaseGate(unittest.TestCase):
    def test_alias_and_audio_reuse_fail_before_io(self):
        for manifest in (dict(event="ac1104_016"), dict(event="alias", clips=[
                dict(source_sha256=contract.REVIVAL_SHA256.lower())]), dict(event="alias", clips=[
                    dict(dgm_name=contract.REVIVAL_CLIP+".dgm")])):
            with self.assertRaisesRegex(RuntimeError, "HOLD_DECODER_LOOP_PHASE"):
                masters._load_clean_visual_binding(manifest=manifest, manifest_path=Path("unread"),
                                                   event=manifest["event"], clean_visual=Path("unread"))
            self.assertEqual(contract.composition_contract_projection(manifest)["event"], manifest["event"])
        contract.require_resolved_movie_clock(dict(event="ac1104_017", clips=[dict(dgm_name="other_LP")]))

    def test_cli_preflight_before_output(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"event.json"
            path.write_text(json.dumps(dict(event="ac1104_016")), encoding="utf-8")
            for clean in (True, False):
                args = argparse.Namespace(manifest=path, clean_visual_only=clean, dry_run=True)
                with self.assertRaisesRegex(SystemExit, "HOLD_DECODER_LOOP_PHASE"):
                    renderer._main(args, [])
            self.assertEqual(list(Path(d).iterdir()), [path])

    def test_retired_writer_cannot_reissue_ready_or_render_prior_inputs(self):
        for fn, args in ((legacy.build_inputs, (None,)), (legacy.load_existing_inputs, (Path("never"),)),
                         (legacy.render, (None, {}))):
            with self.assertRaisesRegex(legacy.Ac1104ExhaustiveError, "HOLD_DECODER_LOOP_PHASE"):
                fn(*args)
        legacy.require_resolved_schedule(["ac1104_017"])

    def test_historical_cli_reads_without_staging(self):
        for args in (["--reuse-inputs"], ["--render"], []):
            with self.assertRaisesRegex(SystemExit, "HOLD_DECODER_LOOP_PHASE"):
                legacy.main(args)
        with patch.object(legacy, "verify_production", return_value={}) as inspect, patch("builtins.print"):
            self.assertEqual(legacy.main(["--verify-existing-production", "--production-root", "old"]), 0)
            inspect.assert_called_once_with(Path("old").resolve(), "ffprobe")

    def test_inspection_does_not_write_verification_or_mark_approval(self):
        probe = dict(streams=[dict(codec_type="video", codec_name="h264", width=416, height=232,
                                   r_frame_rate="30/1", nb_read_frames="4221"),
                              dict(codec_type="audio", codec_name="aac", sample_rate="48000", channels=2)],
                     format=dict(duration=140.7))
        historical = [dict(ordered_events=list(legacy.EDITORIAL_ORDER), audio_profile="no_bgm"),
                      dict(checks=dict(no_exact_duplicate_audience_events=True), status="passed")]
        with patch.object(legacy, "read_json", side_effect=historical), patch.object(
                legacy, "_probe_video", return_value=probe), patch.object(
                legacy, "file_sha256", return_value="f"*64), patch.object(legacy, "write_json") as writer:
            report = legacy.verify_production(Path("old"), "ffprobe")
            writer.assert_not_called()
        self.assertFalse(report["publication_approved"])
        self.assertIn("HOLD_DECODER_LOOP_PHASE", report["status"])


if __name__ == "__main__":
    unittest.main()
