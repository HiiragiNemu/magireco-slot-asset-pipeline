import json
from pathlib import Path
import tempfile
import unittest

from tools.frida_runtime_probe import build_ac4001_standby_material as m
from tools.frida_runtime_probe import build_native416_authoritative_longform_review_hub as hub


def layers():
    items = []
    for i, n in enumerate(m.CUTS[:-1]):
        name = f"clip{i}.dgm"
        movie = dict(movie_name=name, start_frame=n, end_frame_inclusive=m.CUTS[i+1]-1,
                     time_remap_frame=0x7ffffff, movie_flag=0)
        items.append(dict(**movie, movie_resource=movie, z2d_reference=name, position=[512, 288],
                          pivot=[512, 288], scale=[1, 1], rotation=0, opacity=1, final_scale=1,
                          layer_width=1024, layer_height=576, authored_blend_enum=0, effective_renderer_state=1))
    return items


class TestStandby(unittest.TestCase):
    names = [f"clip{i}" for i in range(5)]

    def test_intervals(self):
        rows = m.check_layers(layers(), self.names)
        self.assertEqual([x["source_only_tail_frames"] for x in rows], [0, 10, 0, 0, 10])
        self.assertEqual(rows[-1]["material"], [969, 1219])
        self.assertEqual(rows[-1]["authored"], [959, 1199])

    def test_contract(self):
        for k, value in (("start_frame", 241), ("opacity", .8), ("layer_width", 416),
                         ("z2d_reference", "clip2.dgm")):
            rows = layers()
            rows[1][k] = value
            with self.assertRaises(ValueError):
                m.check_layers(rows, self.names)
        rows = layers()
        rows[0]["movie_resource"]["time_remap_frame"] = 0
        with self.assertRaisesRegex(ValueError, "remap"):
            m.check_layers(rows, self.names)
        with self.assertRaises(ValueError):
            m.check_layers(layers(), ["clip0"]*5)

    def test_no_promotion(self):
        group = dict(family="ac4001", content_type="material", audio_profile="silent",
                     event_container_count=1, unique_complete_presentation_count=5)
        media = [dict(edition="material", frame_count=1219)]
        payload = dict(family="ac4001", schema="ac4001_material_v1", audio_profile="silent",
                       native_presentation_approved=False, publication_approved=False,
                       human_playback_required=True, strict_no_bgm=True, silent_samples=1950400,
                       unique_frames=1219, evidence=dict(parent_default_frames=100,
                       child_first_pass_frames=1199, half_open_intervals=m.check_layers(layers(), self.names)))
        hub._check_standby(group, payload, media)
        for g, p in (({"content_type": "story"}, {}), ({}, {"publication_approved": True}),
                     ({}, {"silent_samples": 0}), ({}, {"unique_frames": 1199})):
            with self.assertRaises(hub.ReviewHubError):
                hub._check_standby(group | g, payload | p, media)

    def test_additive_inherits_all_prior_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"prior.json", Path(tmp)/"revision.json"
            base = dict(schema=hub.SCHEMA, groups=[{"family": "ac0005"}], expected_group_count=1,
                        expected_edition_file_count=1, release_id="zero", hub_root=tmp)
            src.write_text(json.dumps(base))
            delta = dict(schema=hub.SCHEMA, release_id="new", base_index_sha256="A"*64,
                         base_plan=dict(filename=src.name, sha256=hub.file_sha256(src)),
                         append_groups=[dict(family="ac4001", media=[{"edition": "material"}])])
            dst.write_text(json.dumps(delta))
            plan = hub.read_plan(dst)
            self.assertEqual(plan["groups"][:1], base["groups"])
            self.assertEqual([plan["expected_group_count"], plan["expected_edition_file_count"]], [2, 2])
            for bad in (dict(replace_groups=[]), dict(append_groups=[]), dict(base_index_sha256=None),
                        dict(append_groups=delta["append_groups"]*2),
                        dict(append_groups=[dict(family="ac0005", media=[{}])])):
                dst.write_text(json.dumps(delta | bad))
                with self.assertRaises(hub.ReviewHubError):
                    hub.read_plan(dst)
            dst.write_text(json.dumps(delta))
            src.write_text(json.dumps(base)+" ")
            with self.assertRaisesRegex(hub.ReviewHubError, "base plan mismatch"):
                hub.read_plan(dst)

    def test_no_event_level_silence_inference(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = Path(tmp)/"events.csv"
            events.write_text("root,event_key,main_animations,sound_count,control_commands,overlay_count\n"
                              "ac4001,3NzQ!tFr,ac4001_001,0,[],0\n")
            keys = ("components", "z2d_sound_callbacks", "subtitle_z2d_catalog",
                    "subtitle_event_timeline", "event_sound_timeline")
            paths = {k: Path(tmp)/(k+".csv") for k in keys}
            for p in paths.values():
                p.write_text("reference\nother\n")
            paths["events"] = events
            m.check_silence(paths)
            paths["z2d_sound_callbacks"].write_text("reference\nac4001_001_c01\n")
            with self.assertRaisesRegex(ValueError, "z2d_sound_callbacks"):
                m.check_silence(paths)
