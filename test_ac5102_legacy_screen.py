import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tools.frida_runtime_probe import audit_ac5102_legacy_screen as audit
from tools.frida_runtime_probe import build_event_production_manifests as builder
from tools.frida_runtime_probe import composition_contract as cc
from tools.frida_runtime_probe import render_event_manifest as renderer


class TestAttackScreen(unittest.TestCase):
    def test_outside_conflicts_do_not_select_a_winner_inside_the_catalog(self):
        with TemporaryDirectory() as d:
            folder = Path(d)
            for name, event in (("a", "ac6005_014"), ("b", "ac6005_014"), ("c", "ac5102_003")):
                (folder/(name+".json")).write_text(json.dumps({"event": event}), encoding="utf-8")
            self.assertEqual(list(builder.load_composition_plans(folder, catalog_events={"ac5102_003"})),
                             ["ac5102_003"])
            for scope in (None, {"ac6005_014"}, {"ac6005_014", "ac5102_003"}):
                with self.assertRaisesRegex(ValueError, "duplicate composition plan for ac6005_014"):
                    builder.load_composition_plans(folder, catalog_events=scope)

    def test_an_alias_cannot_rescue_a_screen_layer(self):
        for digest, name in cc.ATTACK_BACKGROUNDS.items():
            clip = dict(dgm_name="renamed", source_sha256=digest.lower())
            for role in ("screen_overlay", "loop_screen_overlay"):
                row = dict(dgm_name="renamed", role=role)
                self.assertTrue(cc.unresolved_attack_layers("alias", dict(clips=[row]), [clip]))
                self.assertTrue(cc.unresolved_attack_layers(
                    "alias", dict(clips=[row | dict(dgm_name=name.upper()+".DGM")]), []))
            self.assertFalse(cc.unresolved_attack_layers(
                "material", dict(clips=[dict(dgm_name="renamed", role="background")]), [clip]))
        self.assertFalse(cc.unresolved_attack_layers("ac5102_004", None, []))
        self.assertFalse(cc.unresolved_attack_layers(
            "ac5102_025", dict(clips=[dict(dgm_name="ac5102_lev_nerae_lp", role="screen_overlay")]), []))

    def test_layer_order_and_duration_are_independent_of_blend(self):
        for e in cc.ATTACK_EVENTS:
            with self.assertRaisesRegex(RuntimeError, cc.ATTACK_HOLD):
                cc.require_resolved_movie_clock(dict(event=e.upper(), clips=[]))
            self.assertTrue(cc.unresolved_attack_layers("alias", dict(event=e, clips=[]), []))
        self.assertEqual(audit.intervals(35, 10, 32, 100), dict(
            parent_frames=35, overlap=22, background_only=3, recorded_frames=100, short_by=0, beyond=65))
        self.assertEqual(audit.intervals(39, 14, 18, 38)["short_by"], 1)
        with self.assertRaises(ValueError):
            audit.intervals(39, 14, 40, 40)

    def test_old_ready_is_rejected_before_any_file_or_encoder_access(self):
        with TemporaryDirectory() as d:
            path = Path(d)/"stale.json"
            path.write_text(json.dumps(dict(event="ac5102_003", quality_gates=dict(ready=True,
                            composition_resolved=True))), encoding="utf-8")
            for clean in (True, False):
                with self.assertRaisesRegex(SystemExit, cc.ATTACK_HOLD):
                    renderer._main(argparse.Namespace(manifest=str(path), clean_visual_only=clean), [])
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_generator_marks_all_historical_plans_unresolved(self):
        folder = Path(builder.__file__).parent
        with TemporaryDirectory() as d:
            root = Path(d)
            src = root/"source"
            src.write_bytes(b"not decoded by the manifest generator")
            plans = [json.loads((folder/"composition_plans"/(e+".json")).read_bytes())
                     for e in sorted(cc.ATTACK_EVENTS)]
            self.assertEqual(len(plans), 20)
            inputs = {
                "event-catalog": [dict(event_name=p["event"], classification="native_full_frame_only") for p in plans],
                "event-clips": [dict(event_name=p["event"], dgm_name=z["dgm_name"], source_mp4=str(src),
                                     frame_rate="30/1", media_duration_sec="1.0", width=416, height=232,
                                     media_class="full_frame_landscape") for p in plans for z in p["clips"]],
                "audio-components": [dict(primary_animation="unrelated")],
                "event-sounds": [dict(event_name=p["event"], sound_request_id="1", ogg_exists="yes",
                                      ogg_name=src.name, ogg_path=str(src), sound_duration_ms="100",
                                      timeline_confidence=builder.CHILD_LOCAL_Z2D_SOUND_CONFIDENCE) for p in plans],
                "subtitle-timeline": [dict(event_name="unrelated")],
            }
            args = []
            for name, items in inputs.items():
                path = root/(name+".csv")
                builder.write_csv(path, items, list(items[0]))
                args += ["--"+name, str(path)]
            output = root/"out"
            job = subprocess.run([sys.executable, "-B", builder.__file__, *args, "--out-dir", str(output)],
                                 capture_output=True, text=True, timeout=45)
            self.assertEqual(job.returncode, 0, job.stderr)
            with (output/"event_production_catalog.csv").open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual({x["event_name"] for x in rows}, cc.ATTACK_EVENTS)
            for row in rows:
                self.assertEqual((row["ready"], row["render_ready"], row["composition_resolved"]), ("no",)*3)
                self.assertIn(cc.ATTACK_HOLD, row["errors"])
                manifest = json.loads(Path(row["manifest_path"]).read_bytes())
                self.assertEqual(manifest["classification"], "unresolved_composition")
                gates = manifest["quality_gates"]
                self.assertFalse(gates["ready"] or gates["render_ready"] or gates["composition_resolved"])
                self.assertIn(cc.ATTACK_HOLD, gates["errors"])


if __name__ == "__main__":
    unittest.main()
