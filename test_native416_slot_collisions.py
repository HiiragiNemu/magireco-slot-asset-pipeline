from pathlib import Path
import shutil
import tempfile
import unittest
import wave

import numpy as np

from tools.frida_runtime_probe import ac4902_slot_contract as ac
from tools.frida_runtime_probe import ac0911_bus_contract as bus
from tools.frida_runtime_probe import build_native416_authoritative_longform_review_hub as hub
from tools.frida_runtime_probe import audit_native416_slot_collisions as slots
from tools.frida_runtime_probe import measure_native416_overlap_audio as measure
from tools.frida_runtime_probe import screen_native416_bgm_residue as screen
from tools.frida_runtime_probe.audit_ac0911_release_clocks import placement
from tools.frida_runtime_probe.build_independent_scene_release import build_event_pcm
from tools.frida_runtime_probe.repair_ac0911_bus_leaks import check_voice


class ShutterTests(unittest.TestCase):
    def setUp(self):
        self.chapters = [{} for _ in range(48)]
        self.rows = []
        for n, (event, start) in ac.WINDOWS.items():
            self.chapters[n-1] = dict(event=event, start_frame=start//1600,
                                      end_frame_exclusive=start//1600 + 80)
            for sid, (req, digest) in ac.SOURCES.items():
                self.rows.append(dict(sound_id=sid, request_id=req, source=dict(sha256=digest),
                                      chapter=n, destination_sample=start, samples=ac.LENGTH, bus="SE"))

    def test_only_exact_coincident_shutters(self):
        independent = dict(self.rows[1], chapter=13)
        kept, aliases = ac.partition(self.rows+[independent], self.chapters)
        self.assertEqual(kept, self.rows[::2]+[independent])
        self.assertEqual([a["omitted"] for a in aliases], self.rows[1::2])
        for change in (dict(request_id=892), dict(bus="VOICE"), dict(samples=ac.LENGTH-1),
                       dict(source=dict(sha256="0"*64)), dict(destination_sample=3289601)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                ac.partition([self.rows[0], dict(self.rows[1], **change), *self.rows[2:]], self.chapters)
        for rows in (self.rows[:-1], self.rows+[self.rows[0]], self.rows[::-1]):
            with self.assertRaises(ValueError):
                ac.partition(rows, self.chapters)

    def test_unrelated_chapter_and_cross_family_block(self):
        self.chapters[10]["event"] = "ac4902_060"
        with self.assertRaises(ValueError):
            ac.partition(self.rows, self.chapters)
        with self.assertRaises(hub.ReviewHubError):
            hub._check_clock_revision(dict(family="ac0915", evidence=dict(kind="exact_slot_alias_revision")), {}, [])

    def test_same_size_revision_only_replaces_p12(self):
        root = Path(hub.__file__).parent / "series_proposals"
        a, b = [hub.read_plan(root/f"native416_authoritative_longform_review_hub_v{i}_20261212.json")
                for i in (12, 13)]
        self.assertEqual(len(b["groups"]), 33)
        self.assertEqual([i for i, (x, y) in enumerate(zip(a["groups"], b["groups"])) if x != y], [25])
        old, new = (v["groups"][25] for v in (a, b))
        self.assertEqual(old["evidence"]["sha256"], ac.BASE_SHA)
        self.assertEqual(new["evidence"]["kind"], "exact_slot_alias_revision")
        self.assertEqual(old["clock_plan"], new["clock_plan"])
        self.assertEqual(len({entry["sha256"] for entry in old["media"] + new["media"]}), 6)
        self.assertEqual({entry["frame_count"] for entry in new["media"]}, {19079})

    def test_v14_keeps_prior_correction_but_replaces_ac0911_only(self):
        root = Path(hub.__file__).parent / "series_proposals"
        a, b = [hub.read_plan(root/f"native416_authoritative_longform_review_hub_v{i}_20261212.json")
                for i in (13, 14)]
        changed = [y for x, y in zip(a["groups"], b["groups"], strict=True) if x != y]
        self.assertEqual([x["family"] for x in changed], ["ac0911"])
        self.assertEqual(changed[0]["evidence"]["kind"], "bus_leak_revision")
        self.assertEqual({x["frame_count"] for x in changed[0]["media"]}, {5515})
        self.assertEqual(len({x["sha256"] for g in b["groups"] for x in g["media"]}), 77)


class CollisionTests(unittest.TestCase):
    def test_exact_parent_motion_is_required(self):
        key = dict(index=0, floats=[10, 48, 10, 1, 10, 1, -1], flags=[0, 1, 0])
        node = dict(name="cap0911_a.z2d", motions=[dict(is_z2d_motion=True, keys=[key])],
                    time_remap_pointer=None, children=[])
        top = dict(name="字幕", hash_low=1, hash_high=2, children=[node])
        cut = dict(cut_name="event", instance_offset_frames=0, cut_start_frame=0, nodes=[top])
        cap = dict(scenes=[dict(name="event", cuts=[cut])], layers=[dict(top, speed=1)])
        cb = dict(z2d_name="cap0911_a", function_name="reqSound", exec_frame="0", sound_request_match_count="1")
        self.assertEqual(placement("event", cap, [cb]), (10, cb))
        with self.assertRaises(ValueError):
            placement("event", cap, [dict(cb, exec_frame="2")])
        for obj, field, value in ((cut, "cut_start_frame", 1), (cap["layers"][0], "speed", 2),
                                  (node, "time_remap_pointer", "0x1"),
                                  (key, "floats", [10.5, 48, 10.5, 1, 10.5, 1, -1])):
            before = obj[field]
            obj[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                placement("event", cap, [cb])
            obj[field] = before

    def test_v15_isolated_audio_upgrade(self):
        root = Path(hub.__file__).parent / "series_proposals"
        a, b = [hub.read_plan(root/f"native416_authoritative_longform_review_hub_v{i}_20261212.json")
                for i in (14, 15)]
        changed = [(x, y) for x, y in zip(a["groups"], b["groups"], strict=True) if x != y]
        (old, new), = changed
        self.assertEqual(old["evidence"]["sha256"], bus.V276)
        self.assertEqual(new["review_group_id"], "ac0911_exhaustive_native416_v280")
        self.assertEqual({m["frame_count"] for m in old["media"] + new["media"]}, {5515})
        self.assertEqual(len({m["sha256"] for m in old["media"] + new["media"]}), 6)
        with self.assertRaisesRegex(hub.ReviewHubError, "missing release-specific"):
            hub._check_bus_screen(dict(b, release_id="unrelated"), "")

    def test_grid_check_rejects_wall_time_and_misaligned_decoded_audio(self):
        refs = [dict(bus="SE", request=101, sound=201, parent_sample=0),
                dict(bus="VOICE", request=102, sound=202, parent_sample=16000)]
        ev = dict(start_frame=10, chapter_start_sample=32000, audio=refs)
        cues = [dict(bus=r["bus"], request_id=r["request"], sound_id=r["sound"],
                     source=dict(sha256="F"*64), samples=6000,
                     destination_sample=32000+r["parent_sample"]) for r in refs]
        qa = [dict(request=r["request"], sound=r["sound"], lag=0, cosine=.5) for r in refs]
        bus.check_grid_pair(ev, cues, qa)
        for change in (dict(bus="BGM"), dict(destination_sample=32000+418*48), dict(request_id=999)):
            with self.assertRaises(ValueError):
                bus.check_grid_pair(ev, [cues[0], dict(cues[1], **change)], qa)
        for offset in (1, 239, 4303):
            with self.assertRaises(ValueError):
                bus.check_grid_pair(ev, cues, [qa[0], dict(qa[1], lag=offset)])
        with self.assertRaises(ValueError):
            bus.check_grid_pair(ev, cues, qa[:1])

    def test_withdrawn_route_is_not_audio_authority(self):
        for key in ("sha256", "declared_sha256"):
            for value in bus.WITHDRAWN_ROUTES:
                with self.assertRaisesRegex(RuntimeError, "BGM 551/552"):
                    bus.reject_legacy_audio({"ja": {key: value.lower()}})
        bus.reject_legacy_audio({"none": {"sha256": "1"*64}})
        with self.assertRaisesRegex(hub.ReviewHubError, "withdrawn ac0911"):
            hub._check_bus_screen(dict(groups=[dict(family="ac0911", evidence=dict(kind="sample_clock_revision"))]), "")

    def test_shutter_mask_is_not_blanket_stop(self):
        commands = [[2, 0, 1, t] + [0]*16 + [ref] for t, ref in [(0, 438), (719, 439)]]
        data = {n: commands + [[0xe00380, 0, 0x40000002, 700]] for n in range(464, 468)}
        data[464].append([924, 0, 0x40000002, 700])
        self.assertEqual(measure.control_rows(data)["466"], [])
        data[466].append([924, 0, 0x40000002, 700])
        with self.assertRaises(ValueError):
            measure.control_rows(data)

    def test_leaf_identity_requires_raw_channel_and_unique_delay(self):
        t = {44: (22, 1111, 8)}
        data = [7, 0, 1, 333] + [0]*16 + [20, 0, 0, 0]
        self.assertEqual(slots.validate_leaf({1: [data]}, t, 1, 20, 333, 44), 8)
        for rows in ([data, data], [[8]+data[1:]], [data[:2]+[2]+data[3:]]):
            with self.assertRaises(ValueError):
                slots.validate_leaf({1: rows}, t, 1, 20, 333, 44)

    def test_overlap_includes_nested_pair_but_not_adjacent_or_other_slot(self):
        table = {k: (0, 0, slot) for k, slot in enumerate([8, 8, 9, 8, 8])}
        cues = [dict(sound_id=i, start=t, samples=n)
                for i, (t, n) in enumerate([(0, 100), (5, 5), (7, 40), (10, 90), (100, 8)])]
        self.assertEqual([(a["sound_id"], b["sound_id"]) for _, a, b in slots.same_slot(cues, table)],
                         [(0, 1), (0, 3)])

    def test_incomplete_trace_rejected(self):
        with self.assertRaises(ValueError):
            slots.check_trace({"complete": False}, {})

    def test_alignment_is_not_native_timing(self):
        rng = np.random.default_rng(712)
        x, y = rng.normal(size=(2, 6000, 2))
        observed = np.pad(.4*x+.6*y, ((239, 0), (0, 0)))
        self.assertEqual(measure.match_position(x, observed, 0)["lag"], 239)
        self.assertEqual(measure.projection(x, y, observed[239:])["status"], "both_sources_supported")
        self.assertEqual(measure.projection(x, x, x)["status"], "indistinguishable")
        self.assertEqual(measure.projection(x*0, y, y)["status"], "zero_source_in_overlap")
        self.assertEqual(measure.projection(x*1e-6, y, y)["status"], "source_below_minus_80dbfs_peak")

    def test_frame_voice_refuses_child_only_or_wrong_speaker(self):
        v = dict(timing_scope="event_global_exact_parent_scene_and_motion_key",
                 event_global_start_resolved=True, callback_exec_frame=0, event_global_start_frame=10,
                 start_ms=333, z2d_name="cap", request_id="8040", timing_override_source="test",
                 timing_override_sha256="ABC")
        s = dict(event_global_start_frame=10, voice_start_ms=333, start_ms=333,
                 z2d_name="cap", speaker_code="kuroe", voice_request_id="8040")
        self.assertEqual(check_voice(v, s)["sha256"], "ABC")
        for a, b in ((dict(v, event_global_start_resolved=False), s), (v, dict(s, speaker_code="kuro")),
                     (v, dict(s, voice_request_id="8041")), (dict(v, event_global_start_frame=0), s)):
            with self.assertRaises(ValueError):
                check_voice(a, b)

    def test_bgm_template_crosses_fft_block(self):
        rng = np.random.default_rng(42)
        x = rng.normal(size=screen.SEGMENT).astype("<f8")
        templates = {551: x.tobytes()}
        track = np.zeros(340000)
        start = (1 << 18)-4000
        self.assertEqual(screen.find_references(track, templates)["551"]["score"], 0)
        track[start:start+len(x)] = x
        found = screen.find_references(track, templates)["551"]
        self.assertEqual(found["sample"], start*screen.DOWNSAMPLE)
        self.assertGreater(found["score"], .99)

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires ffmpeg")
    def test_event_limiter_compensates_start_and_last_sample(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder)/"impulse.wav"
            out = Path(folder)/"mix.f32le"
            samples = np.zeros((4800, 2), dtype="<i2")
            samples[0] = 9000
            samples[-1] = -8000
            with wave.open(str(src), "wb") as stream:
                stream.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
                stream.writeframes(samples.tobytes())
            event = dict(event="fixture", audio_layers=[dict(path=src, start_ms=100)], presentation_samples=9600)
            build_event_pcm(event, output=out, ffmpeg=shutil.which("ffmpeg"))
            pcm = np.fromfile(out, dtype="<f4").reshape(-1, 2)
            self.assertEqual(pcm.shape, (9600, 2))
            self.assertEqual(np.flatnonzero(pcm[:, 0]).tolist(), [4800, 9599])
