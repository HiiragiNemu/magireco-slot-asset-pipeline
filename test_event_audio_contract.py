"""Synthetic negative controls for the direct-event replay gate (no media required)."""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.frida_runtime_probe import build_event_production_manifests as builder
from tools.frida_runtime_probe import build_sp_story_chapter_reviews as story
from tools.frida_runtime_probe import event_audio_contract as gate
from tools.frida_runtime_probe import render_event_manifest as render


def direct(req, delay=0):
    name, digest, duration, _ = gate.LEAVES[req]
    return dict(source="event_audio_component", request_id=req, start_ms=delay, duration_ms=duration,
                ogg_name=name, path=name, source_sha256=digest)


class EventAudioTests(unittest.TestCase):
    def test_numeric_prefix_is_not_a_bank_or_request(self):
        self.assertEqual(len(gate.SHARED_BANK), 12)
        for req, (other, name, ms, digest) in gate.SHARED_BANK.items():
            leaf = dict(source="z2d_req_sound", request_id=req, ogg_name=name,
                        duration_ms=ms, path=name, source_sha256=digest)
            valid = dict(leaf_request_id=req, ogg_name=name, duration_ms=ms)
            self.assertFalse(gate.component_errors([valid]))
            self.assertTrue(gate.component_errors([dict(valid, leaf_request_id=other)]))
            with patch.object(gate, "_digest", return_value=digest):
                self.assertFalse(gate.audio_errors("control", [leaf]))
                for bad in [dict(request_id="0"+other), dict(request_id="99999"),
                            dict(duration_ms=0), dict(path=gate.WRONG_PARENT), dict(source_sha256="")]:
                    self.assertTrue(gate.audio_errors("control", [leaf | bad]))
            with patch.object(gate, "_digest", return_value="0"*64):
                self.assertTrue(gate.audio_errors("control", [leaf]))
        self.assertEqual(gate.SHARED_BANK["8301"][:2], ("8300", "snd_26500_bank10_ogg_06699.ogg"))
        self.assertFalse(gate.audio_errors("control", [dict(request_id="1942", ogg_name=gate.WRONG_PARENT)]))

    def test_manifest_cli_checks_before_duplicate_collapse_and_preserves_siblings(self):
        events = ("ac_test_001", "ac_test_002", "ac0501_021", "ac4920_007")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root/"test.ogg"
            src.write_bytes(b"synthetic component")
            def cue(event, req, duration):
                return dict(primary_animation=event, leaf_request_id=req, start_ms=0,
                            duration_ms=duration, ogg_name=src.name, ogg_path=str(src))
            inputs = {
                "event-catalog": [dict(event_name=e, classification="native_full_frame_only",
                                       automatic_candidate="yes")
                                  for e in events],
                "event-clips": [dict(event_name=e, dgm_name=e, source_mp4=str(src), width=416,
                                     height=232, frame_rate="30/1", event_end_ms=1000,
                                     media_class="full_frame_landscape", media_duration_sec="1.0",
                                     interval_confidence="exact_duration_unique") for e in events],
                "audio-components": [cue(events[0], "1", 600), cue(events[0], "1", 600),
                                     cue(events[1], "1", 600), cue(events[1], "1", 601),
                                     cue(events[2], "638", 0), cue(events[3], "2010", 0)],
                "event-sounds": [dict(event_name=e, ogg_exists="yes", sound_request_id="42",
                                      sound_duration_ms=100, ogg_name=src.name, ogg_path=str(src),
                                      timeline_confidence=builder.CHILD_LOCAL_Z2D_SOUND_CONFIDENCE)
                                 for e in events],
                "subtitle-timeline": [dict(event_name="unused")],
            }
            args = []
            for name, items in inputs.items():
                path = root/(name+".csv")
                builder.write_csv(path, items, list(items[0]))
                args.extend(["--"+name, str(path)])
            output = root/"output"
            job = subprocess.run([sys.executable, "-B", builder.__file__, *args, "--out-dir", str(output),
                                  "--composition-plans", str(root/"no_plans")],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(job.returncode, 0, job.stderr)
            with (output/"event_production_catalog.csv").open(encoding="utf-8-sig", newline="") as stream:
                results = {r["event_name"]: r for r in csv.DictReader(stream)}
            self.assertEqual(set(results), set(events))
            for e in events:
                row = results[e]
                result = json.loads(Path(row["manifest_path"]).read_bytes())
                gates = result["quality_gates"]
                self.assertEqual(gates["direct_audio_checks_passed"], e == events[0])
                # The healthy sibling still has a separate unresolved child cue.
                self.assertIn("unresolved_parent_dgm_to_child_z2d_instantiation_offset", gates["errors"])
                self.assertFalse(gates["audio_timeline_ready"])
                self.assertEqual(row["audio_timeline_ready"], "no")
                self.assertEqual((row["render_ready"], row["ready"]), ("no", "no"))
            self.assertIn("component_conflicting_duplicate:1", results[events[1]]["errors"])
            self.assertIn("direct_leaf_request_set", results[events[2]]["errors"])
            self.assertIn("stage_change_marker_and_stop_unresolved", results[events[3]]["errors"])

    def test_partial_parent_zero_duration_and_old_ready(self):
        for event in ("ac0501_021", "ac4007_001"):
            key, leaves = gate.EVENTS[event]
            rows = [direct(*leaf) for leaf in leaves]
            seen = {z["ogg_name"]: z["source_sha256"] for z in rows}
            code = hex(int.from_bytes(key.encode(), "little"))
            with patch.object(gate, "_digest", side_effect=lambda path: seen[path.name]):
                self.assertEqual([], gate.audio_errors(event, rows, code))
                for changed in (rows[1:], rows + rows[:1],
                                [dict(rows[0], source="z2d_req_sound"), *rows[1:]],
                                [dict(rows[0], start_ms=1), *rows[1:]],
                                [dict(rows[0], duration_ms=0), *rows[1:]],
                                [dict(rows[0], source_sha256="0"*64), *rows[1:]]):
                    self.assertTrue(gate.audio_errors(event, changed))
                self.assertIn("direct_event_key_mismatch", gate.audio_errors(event, rows, "0x0"))
            with patch.object(gate, "_digest", return_value="1"*64):
                self.assertTrue(gate.audio_errors(event, rows))
            with patch.object(gate, "_digest", side_effect=FileNotFoundError()):
                self.assertTrue(gate.audio_errors(event, rows))

    def test_known_holds_are_not_fixed_by_correct_files(self):
        for event in ("ac6002_016", "ac4920_011"):
            rows = [direct(*leaf) for leaf in gate.EVENTS[event][1]]
            seen = {z["ogg_name"]: z["source_sha256"] for z in rows}
            with patch.object(gate, "_digest", side_effect=lambda path: seen[path.name]):
                self.assertEqual([], gate.binding_errors(event, rows))
                self.assertTrue(gate.audio_errors(event.upper(), rows))
                if event == "ac4920_011":
                    extra = dict(source="z2d_req_sound", request_id="2010")
                    self.assertIn("stage_change_parent_not_a_play", gate.binding_errors(event, rows+[extra]))

    def test_old_ready_manifest_rechecked_before_writing(self):
        bad = dict(event="ac0501_021", audio=[], quality_gates=dict(
            ready=True, render_ready=True, audio_timeline_ready=True, composition_resolved=True))
        with TemporaryDirectory() as tmp:
            src = Path(tmp)/"source.json"
            dest = Path(tmp)/"plan"
            src.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "direct_leaf_request_set"):
                story.prepare_manifest(src, plan_dir=dest, manifest_dir=dest)
            with self.assertRaisesRegex(ValueError, "direct_leaf_request_set"):
                story.resolve_event(bad, clean_visual=dest, clean_report=dest, translations={})
            with self.assertRaisesRegex(SystemExit, "direct_leaf_request_set"):
                render._main(argparse.Namespace(manifest=str(src), clean_visual_only=False), [])
            self.assertFalse(dest.exists())

    def test_static_duplicate_and_distinct_delays(self):
        a = dict(leaf_request_id="2009", start_ms="0", duration_ms="5654",
                 smz_matches_leaf_request="yes", ogg_duration_match="yes",
                 leaf_sound_code="8806", reqdata_type="31", ogg_name=gate.LEAVES["2009"][0])
        self.assertEqual([], gate.component_errors([a, dict(a), dict(a, start_ms="7")]))
        for delta in (dict(ogg_duration_match="no"), dict(smz_matches_leaf_request="no"),
                      dict(leaf_sound_code="8830"), dict(reqdata_type="bad"), dict(duration_ms="0"),
                      dict(ogg_name=gate.WRONG_PARENT)):
            self.assertTrue(gate.component_errors([a, a | delta]))
        self.assertTrue(gate.audio_errors("unrelated", [dict(direct("2009"), path=gate.WRONG_PARENT)]))
        self.assertFalse(gate.audio_errors("unrelated", []))
        self.assertTrue(gate.audio_errors("ac0501_021", [None]))

    def test_voice_requires_identity_and_never_uses_loose_bus(self):
        row = direct("1254")
        digest = row["source_sha256"]
        self.assertEqual(story.scene_audio_role(row, set(), digest=digest), "voice")
        exact = dict(row, volume_bus="VOICE", volume_kind_value=2,
                     strict_no_bgm_disposition="RETAIN_VERIFIED_VOICE",
                     timing_evidence="official_event_audio_component_event_global_start")
        self.assertEqual(story.scene_audio_role(exact, set(), digest=digest), "voice")
        for changed, h in ((row, ""), (row, "0"*64), (dict(row, request_id="1240"), digest),
                           (dict(row, volume_bus="VOICE"), digest),
                           (dict(exact, volume_bus="SE", volume_kind_value=1,
                                 strict_no_bgm_disposition="RETAIN_VERIFIED_SE"), digest),
                           (row, story.KNOWN_MUSIC["225"][1])):
            with self.assertRaises(ValueError):
                story.scene_audio_role(changed, set(), digest=h)
