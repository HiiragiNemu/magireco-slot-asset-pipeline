import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import repair_native416_presentation_grid as grid
from tools.frida_runtime_probe import verify_slot_surface_cadence as surface


class SurfaceTests(unittest.TestCase):
    def test_focused_surface_only(self):
        layer = "abcd123 SurfaceView["+surface.PKG+"/"+surface.PKG+".SlotMainActivity](BLAST)#103"
        line = "RequestedLayerState{"+layer+" parentId=101}"
        self.assertEqual(surface.surface("another\n"+line+"\n"), layer)
        for invalid in (line+"\n"+line, line.replace("SlotMain", "Other"), line.replace("#103", "#103;input")):
            with self.assertRaises(ValueError):
                surface.surface(invalid)

    def test_intervals_ignore_unpresented(self):
        data = "7000000\n"+"".join(f"1 {i*14000000} 0\n" for i in range(1, 40))
        a = surface.cadence(data+"1 9223372036854775807 0\n0 0 0\n")
        self.assertEqual(a["intervals_by_nearest_vsync"], {2: 38})
        self.assertEqual(a["ignored"], 2)
        for invalid in (data+"1 1 1", "1\n1 2 3", data+"1 2", data+"1 546000000 0"):
            with self.assertRaises(ValueError):
                surface.cadence(invalid)

    def test_display_rebind_drops_receipt(self):
        line = ("RequestedLayerState{ab7 SurfaceView["+surface.PKG+"/"+surface.PKG+
                ".SlotMainActivity](BLAST)#7 parentId=1}").encode()
        with patch.object(surface.device, "state", side_effect=[dict(logical=13), dict(logical=14)]), \
                patch.object(surface.device, "adb", side_effect=[line, b"", line]) as adb:
            with self.assertRaisesRegex(ValueError, "binding changed"):
                surface.observe()
        self.assertTrue(all(c.args[0] == "shell" and c.args[1].startswith("dumpsys")
                            for c in adb.call_args_list))


class PresentationTests(unittest.TestCase):
    def test_bound_v22_set(self):
        plan = grid.hub.read_plan(grid.PLAN)
        old = grid.base()
        actions = []
        for prior, current in zip(old["groups"], plan["groups"], strict=True):
            f = prior["family"]
            if f not in grid.FAMILIES:
                self.assertEqual(prior, current)
                continue
            self.assertEqual(current["evidence"]["kind"], grid.KIND)
            for a, b in zip(prior["media"], current["media"], strict=True):
                mode = grid.action(f, b["edition"])
                self.assertEqual((a["edition"], a["frame_count"]), (b["edition"], b["frame_count"]))
                self.assertEqual(a["sha256"] == b["sha256"], mode == "unchanged")
                actions.append(mode)
        self.assertCountEqual(actions, ["caption"]*14 + ["stream_copy"]*14 + ["unchanged"]*2 + ["alpha_link"])

    @unittest.skipUnless(os.name == "nt" and shutil.which("pwsh"), "NTFS junction rehearsal")
    def test_isolated_rollback_preserves_versions(self):
        from test_build_native416_authoritative_longform_review_hub import Native416ReviewHubTests, media_probe
        with tempfile.TemporaryDirectory() as tmp, patch.object(grid.hub, "probe_media", return_value=media_probe()):
            root = Path(tmp).resolve()
            plan = Native416ReviewHubTests().make_plan(root)
            source = root/"mini.json"
            source.write_text(json.dumps(plan))
            hub = Path(plan["hub_root"])
            previous = Path(plan["expected_previous_current_target"])
            previous.mkdir()
            hub.mkdir()
            current = hub/"CURRENT_REVIEW"
            grid.hub._create_junction(current, previous)
            result = grid.hub.build(source, dry_run=False, publish_current_link=True)
            release = Path(result["release_root"])
            self.assertTrue(current.samefile(release))
            run = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-File", release/"ROLLBACK.ps1"],
                                 text=True, capture_output=True, check=True)
            self.assertIn("ROLLBACK_CURRENT_LINK_COMPLETE", run.stdout)
            self.assertTrue(current.samefile(previous))
            self.assertEqual(len(list(release.rglob("*.mp4"))), 3)

    def test_only_disjoint_runtime_exit(self):
        rows = [dict(family="demo", page="1", event="A", start="1", end="11",
                     first="0", stop="9", basis="PARENT_RUNTIME_KEY"),
                dict(family="demo", page="2", event="A", start="9", end="12",
                     first="9", stop="12", basis="PARENT_RUNTIME_KEY")]
        cues = {k: [dict(start_ms=1, end_ms=366, text=k+"1"), dict(start_ms=300, end_ms=400, text=k+"2")]
                for k in ("ja", "zh")}
        with patch.dict(grid.METRICS, demo=(2, 1, 1)):
            new, _, counts = grid.revision("demo", rows, {"1": 9}, cues)
            self.assertEqual(counts["final_pairs"], 0)
            self.assertEqual(counts["original_pairs"], 1)
            self.assertEqual(new["zh"][0], dict(start_ms=0, end_ms=300, text="zh1"))
            self.assertEqual(cues["zh"][0]["end_ms"], 366)
            for bad in (dict(stop="10"), dict(first="2"), dict(basis="PARENT_STATIC_KEY"),
                        dict(basis="CHILD_LOCAL_ONLY")):
                with self.assertRaises(ValueError):
                    grid.revision("demo", [dict(rows[0], **bad), rows[1]], {"1": 9}, cues)

    def test_cannot_lose_a_draft_or_move_an_unbound_clock(self):
        rows = [dict(family="demo", page="1", event="A", start="1", end="3",
                     first="", stop="", basis="LISTENING_DRAFT_RETAIN")]
        cues = {k: [dict(start_ms=19, end_ms=100, text=k)] for k in ("ja", "zh")}
        with patch.dict(grid.METRICS, demo=(1, 0, 0)):
            self.assertEqual(grid.revision("demo", rows, {}, cues)[0], cues)
            rows[0].update(first="0", stop="3")
            with self.assertRaises(ValueError):
                grid.revision("demo", rows, {}, cues)

    def test_glyph_not_just_frame_presence(self):
        img = np.zeros((5, 24, 40), np.uint8)
        cue = [dict(start_ms=33, end_ms=100)]
        gold = img.copy()
        gold[1:3, 5:12, 0:20] = 200
        valid = grid.compare_pixels(img, gold, gold, cue, "demo", "ja")
        self.assertEqual(valid["visible"], 2)
        for bad in (img, np.roll(gold, 15, axis=2), np.roll(gold, -1, axis=0), np.roll(gold, 1, axis=0)):
            with self.assertRaises(ValueError):
                grid.compare_pixels(img, gold, bad, cue, "demo", "ja")

    def test_transition_does_not_admit_old_audio(self):
        plan = dict(base_plan=dict(filename=grid.fx.PLAN.name, sha256=grid.alpha.PLAN),
                    release_id=grid.RELEASE, base_index_sha256=grid.BASE_INDEX,
                    replace_groups=[dict(family=f, evidence=dict(kind=grid.KIND),
                                    review_group_id=f+"_exhaustive_native416_v334") for f in grid.FAMILIES])
        parent = dict(release_id=grid.fx.RELEASE)
        grid.guard(plan, parent)
        for bad in (dict(base_index_sha256="1"*64), dict(append_groups=[]),
                    dict(replace_groups=plan["replace_groups"][:-1]), dict(release_id=grid.fx.RELEASE)):
            with self.assertRaises(ValueError):
                grid.guard(dict(plan, **bad), parent)
        plan["replace_groups"][0]["evidence"]["kind"] = "limiter_clock_revision"
        with self.assertRaises(ValueError):
            grid.guard(plan, parent)

    def test_revision_scope(self):
        self.assertEqual(sum(n[0] for n in grid.METRICS.values()), 181)
        self.assertEqual(sum(n[1] for n in grid.METRICS.values()), 44)
        self.assertEqual(sum(n[2] for n in grid.METRICS.values()), 19)
        self.assertEqual(grid.action("ac7118", "material"), "stream_copy")
        self.assertEqual(grid.action("ac1101", "none"), "alpha_link")
        self.assertEqual(grid.action("ac1104", "none"), "unchanged")
        self.assertEqual(grid.action("ac7205", "none"), "stream_copy")
        self.assertEqual(grid.action("ac7205", "zh"), "caption")
        for bad in grid.history.HOLD:
            with self.assertRaises(ValueError):
                grid.action(bad, "zh")

    def test_implicit_profile_only_for_pinned_ac0917(self):
        old = dict(family="ac0917", review_group_id="ac0917_exhaustive_native416_v265",
                   media=[dict(sha256=x) for x in "abc"])
        entries = [dict(family="ac0917", audio_profile="no_bgm", **m) for m in old["media"]]
        with patch.object(grid, "base", return_value={"hub_root": "."}), \
                patch.object(grid, "pinned", return_value=entries):
            self.assertEqual(grid.audio_profile(old), "no_bgm")
            entries[1]["audio_profile"] = "with_bgm"
            with self.assertRaises(ValueError):
                grid.audio_profile(old)
            with self.assertRaises(ValueError):
                grid.audio_profile(dict(old, family="ac1102"))
