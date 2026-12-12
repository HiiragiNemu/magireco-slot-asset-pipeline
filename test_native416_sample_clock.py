import json
import struct
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import rebuild_native416_sample_clock as clock
from tools.frida_runtime_probe import audit_native416_playback as audit
from tools.frida_runtime_probe import audit_native416_audio_sources as package
from tools.frida_runtime_probe import build_native416_authoritative_longform_review_hub as hub
from tools.frida_runtime_probe import build_ac0911_exhaustive_authoritative_longform as challenge
from tools.frida_runtime_probe.build_exhaustive_unique_longform import chapter_audio_command


class NativeClockTests(unittest.TestCase):
    def test_package_index_offsets_and_identity_uniqueness(self):
        bounds = struct.pack("<3I", 0, 100, 450)
        self.assertEqual(package.offsets(bounds, 2, 450), (0, 100, 450))
        for bad in (bounds[:-1], struct.pack("<3I", 0, 0, 450), struct.pack("<3I", 0, 100, 449)):
            with self.assertRaises(ValueError):
                package.offsets(bad, 2, 450)
        first = struct.pack("<HHiHH", 9515, 9900, 0, 3, 0)
        self.assertEqual(package.identities(bytes(7)+first)[9515], (9900, "snd_09515_bank03_ogg_09900.ogg"))
        with self.assertRaises(ValueError):
            package.identities(bytes(7)+first+first)

    def test_sequence_uses_delay_and_both_reference_fields(self):
        data = bytearray(0x66A00)
        for pos, ref, delay in ((0x668E0, 2132, 0), (0x66940, 225, 14520)):
            struct.pack_into("<I", data, pos+12, delay)
            struct.pack_into("<II", data, pos+80, ref, ref)
        data[0x665F4:0x665F9] = b"9515_"
        data[0x6682C:0x66835] = b"9521_seq_"
        for pos in (0x6663C, 0x668E0):
            data[pos+40:pos+72] = package.REQ.encode("ascii")
        self.assertEqual([x["ref"] for x in package.sequence(data)], [2132, 225])
        for pos in (0x668E0+80, 0x66940+84, 0x66940+12, 0x6663C+40):
            bad = bytearray(data)
            bad[pos] ^= 1
            with self.assertRaises(ValueError):
                package.sequence(bad)

    def test_exact_or_fail_closed(self):
        cue = dict(volume_kind_value=2, volume_bus="VOICE", start_ms=33, start_frame=1,
                   timing_evidence="same_run_parent_DGM_event_global_Z2D_key_plus_exact_child_callback_frame_0")
        self.assertEqual(clock.start_sample(cue), 1600)
        self.assertEqual(clock.start_sample(dict(cue, start_frame=None)), 1584)
        for override in (dict(volume_bus="BGM"), dict(start_frame=2), dict(start_ms=-1),
                         dict(timing_evidence="exact_gdb_child_frame_callback_frame_and_official_ogg")):
            with self.assertRaises(ValueError):
                clock.start_sample(dict(cue, **override))

    def test_aggregate_duration_cannot_hide_bad_packets(self):
        packets = [dict(pts=i * 1024, duration=1024) for i in (-1, 0, 1, 2)]
        packets[-1]["duration"] = 1152
        packets.append(dict(pts=3200, duration=1))
        metrics = clock.packet_metrics(packets, 2)
        self.assertEqual(metrics["end_error_samples"], 1)
        with self.assertRaises(ValueError):
            audit.clock_status(metrics, False)
        ok = [dict(pts=i * 1024, duration=1024) for i in (-1, 0, 1, 2, 3)]
        ok[-1]["duration"] = 128
        self.assertEqual(audit.clock_status(clock.packet_metrics(ok, 2), True), "EXACT")
        ok[1]["duration"] -= 1
        self.assertFalse(clock.clean(clock.packet_metrics(ok, 2)))

    def test_review_only_packet_variance(self):
        metrics = dict(single_tick_packets=0, internal_duration_errors=2, end_error_samples=0,
                       max_pts_error_samples=448)
        self.assertEqual(audit.clock_status(metrics, False), "LEGACY_NONUNIFORM_REVIEW_REQUIRED")
        for changed in (dict(max_pts_error_samples=4096), dict(end_error_samples=49)):
            with self.assertRaises(ValueError):
                audit.clock_status(dict(metrics, **changed), False)
        with self.assertRaises(ValueError):
            audit.clock_status(metrics, True)

    def test_audio_is_trimmed_before_join(self):
        rows = [dict(path=f"{i}.mp4", video_frames=n) for i, n in enumerate((2550, 2550, 30))]
        command = chapter_audio_command("ffmpeg", rows, Path("mix.m4a"))
        graph = command[command.index("-filter_complex")+1]
        self.assertEqual(graph.count("atrim=end_sample=4080000"), 2)
        self.assertIn("atrim=end_sample=48000", graph)
        self.assertTrue(graph.endswith("concat=n=3:v=0:a=1,asettb=1/48000,asetpts=N[a]"))
        with self.assertRaises(ValueError):
            chapter_audio_command("ffmpeg", [dict(path="bad", video_frames=-1)], Path("mix.m4a"))

    def test_silence_and_offset(self):
        grid = [dict(start_frame=0, end_frame_exclusive=3), dict(start_frame=3, end_frame_exclusive=6)]
        clock.grid(grid, 6)
        with self.assertRaises(ValueError):
            clock.grid([grid[0], dict(grid[1], start_frame=2)], 6)
        ref = np.zeros((9600, 2), np.float32)
        ref[100:120] = 1
        self.assertEqual(clock.similarity(ref, ref, grid), 1)
        for pos in (200, 6800):
            bad = ref.copy()
            bad[pos:pos+50] = 1
            with self.assertRaises(ValueError):
                clock.similarity(ref, bad, grid)

    @patch.object(clock, "ogg_samples", return_value=32124)
    def test_ogg_priming_needs_eos_confirmation(self, _):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"test.ogg"
            p.write_bytes(b"fixture")
            self.assertTrue(clock.duration_matches(p, 31996, 669))
            self.assertFalse(clock.duration_matches(p, 31995, 669))
            self.assertFalse(clock.duration_matches(p, 31996, 680))

    def test_retired_shutter_source_cannot_be_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp)/"manifest.json"
            manifest.write_text(json.dumps({"schema": "ac0908_exhaustive_authoritative_longform_v2"}))
            with self.assertRaisesRegex(RuntimeError, "retired"):
                challenge.revised_outcomes({}, manifest)

    def test_final_revision_preserves_six_repaired_groups(self):
        root = Path(hub.__file__).parent / "series_proposals"
        def plan(n):
            return hub.read_plan(root/f"native416_authoritative_longform_review_hub_v{n}_20261212.json")
        old, new = plan(11), plan(12)
        changed = {g["family"] for g, b in zip(new["groups"], old["groups"], strict=True) if g != b}
        self.assertEqual(changed, hub.PRIMING_FAMILIES)
        self.assertEqual(len({x["sha256"] for g in new["groups"] for x in g["media"]}), 77)
        self.assertEqual(len(new["groups"]), 33)
        self.assertEqual(set(clock.EDITS), set(hub.REPAIRED_CHAPTERS))
        self.assertFalse({g["family"] for g in new["groups"]} & {"ac6003", "ac6004", "ac6005"})

    def test_partial_or_stale_repair_rejected(self):
        with self.assertRaises(hub.ReviewHubError):
            hub._check_clock_revision(dict(family="ac0908"), {}, [])
        with self.assertRaises(hub.ReviewHubError):
            hub._check_padding_revision(dict(family="ac7101"), {}, [])

    def test_bound_frame_count_reuse_still_reads_probe(self):
        base = dict(duration_sec=2.0, probe_sha256="X")
        with patch.object(hub, "probe_base_media", return_value=base) as read:
            result = hub.probe_media(Path("video"), prior=dict(probe_sha256="X", frame_count=60))
            self.assertEqual(result["frame_count"], 60)
            read.assert_called_once()
