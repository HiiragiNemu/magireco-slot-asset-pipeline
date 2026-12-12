from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from tools.frida_runtime_probe import build_ac4913_countdown as m
from tools.frida_runtime_probe import build_native416_authoritative_longform_review_hub as hub
from tools.frida_runtime_probe import audit_native416_v19_boundaries as bounds


def linked():
    return [dict(event_key=m.KEYS[i*2], parent_request_id=str(i+1857), leaf_request_id=str(leaf),
                 leaf_sound_code=str(sid), start_ms=str(ms)) for i in range(3)
            for leaf, sid, ms in [(1855, 8700, 0), m.RESULTS[i], m.MUSIC[i]]]


def sources():
    return {m.COMMON: np.arange(120), **{h: 1000*(i+1)+np.arange(130) for i, h in enumerate(m.OUTCOMES)}}


def sounds():
    return {sid: np.full((n, 2), .1*(i+1), dtype="<f4") for i, (sid, n) in enumerate(m.SE_LENGTHS.items())}


class Countdown(unittest.TestCase):
    def test_padding_measured_in_stereo_samples_not_bytes(self):
        x = np.zeros((128, 2), dtype="<f4")
        x[7, 0] = 1.
        x[33, 1] = -1.e-9
        self.assertEqual(bounds.pcm_facts(x)["last_nonzero"], 33)
        self.assertEqual(bounds.pcm_facts(x)["trailing_zero_samples"], 94)
        for bad in (x[:, :1], np.zeros_like(x), x + np.nan):
            with self.assertRaises(ValueError):
                bounds.pcm_facts(bad)

    def test_reject_silent_relabel_or_duplicate_in_review_delta(self):
        old = [dict(family=f"ac{1000+i%34}", sha256=f"{i:064X}", edition=("none", "ja", "zh")[i//34],
                    primary_review=i < 34, automatic_qa="PASSED", audio_profile="no_bgm", duration_seconds=10)
               for i in range(78)]
        new = [*old, dict(old[0], family="ac4913", sha256="F"*64)]
        self.assertEqual(bounds.compare(new, old), 350)
        for element, change in [(1, dict(edition="zh")), (78, dict(sha256=old[0]["sha256"])),
                                (78, dict(audio_profile="with_bgm")), (1, dict(family="ac6004")),
                                (78, dict(primary_review=False))]:
            changed = deepcopy(new)
            changed[element].update(change)
            with self.assertRaises(ValueError):
                bounds.compare(changed, old)

    def test_pinned_inventory(self):
        plan = m.load(m.PLAN)
        self.assertEqual(m.file_sha256(m.PLAN), m.PLAN_SHA)
        self.assertEqual(sum(r["frames"] for r in plan["sources"]), 510)
        self.assertEqual(len({r["raw_sha256"] for r in plan["sources"]}), 7)
        self.assertEqual({r["index"] for r in plan["sources"]}, set(range(4387, 4394)))

    def test_singleton_requires_every_bus_even_if_excluded(self):
        rows = linked()
        m.check_components(rows[::-1])
        for bad in [rows[:-1], rows+[rows[-1]], rows[1:]+[rows[-1]],
                    [{**rows[0], "event_key": m.KEYS[1]}]+rows[1:],
                    rows[:-1]+[{**rows[-1], "start_ms": "0"}]]:
            with self.assertRaises(ValueError):
                m.check_components(bad)
        with self.assertRaises(hub.ReviewHubError):
            hub._check_singletons({}, [dict(family="ac4913", media=[{}])])

    def test_layer_is_not_an_order_hint(self):
        movie = dict(movie_name="a.dgm", start_frame=65, end_frame_inclusive=129, time_remap_frame=0x7ffffff,
                     movie_flag=0)
        layer = dict(movie_resource=movie, z2d_reference="a.dgm", authored_layer_reference="a.dgm",
                     start_frame=65, end_frame_inclusive=129, position=[512, 288], pivot=[512, 288],
                     rotation=0, opacity=1, scale=[1, 1], final_scale=1, layer_width=1024, layer_height=576,
                     authored_blend_enum=0, effective_renderer_state=1)
        self.assertEqual(m.check_layer(layer, 65, 130), "a")
        for change in [dict(start_frame=64), dict(movie_resource=dict(movie, time_remap_frame=0)),
                       dict(authored_layer_reference="b.dgm"), dict(opacity=.7), dict(position=[0, 0])]:
            with self.assertRaises(ValueError):
                m.check_layer({**layer, **change}, 65, 130)

    def test_only_lp_can_repeat(self):
        for count in (140, 184, 175):
            self.assertEqual(m.frame_map(count), list(range(130))+list(range(65, 65+count-130)))
        for count in (129, 195):
            with self.assertRaises(ValueError):
                m.frame_map(count)

    def test_all_outcomes_one_intro_and_untrimmed_tails(self):
        sound = sounds()
        sound[8700][:192000] = .02
        video, track, edits = m.compose(sources(), sound)
        self.assertEqual((len(video), len(track)), (619, 990400))
        self.assertEqual(len(set(video)), 510)
        np.testing.assert_array_equal(video[:120], np.arange(120))
        self.assertEqual([x["lp_tail"] for x in edits], [10, 54, 45])
        self.assertEqual([x["result_start_sample"] for x in edits], [288800, 512800, 807200])
        for i, edit in enumerate(edits):
            a, b = edit["interval"]
            np.testing.assert_array_equal(video[a:a+130], sources()[edit["host"]])
            self.assertEqual(video[b-1], (i+1)*1000+65+edit["lp_tail"]-1)
            p = edit["result_start_sample"]
            end = p+edit["samples"]
            self.assertAlmostEqual(float(track[a*1600, 0]), .1*m.GAIN)
            self.assertAlmostEqual(float(track[p+379, 0]), (.3+i*.1)*m.GAIN)
            self.assertAlmostEqual(float(track[p+380, 0]), (.2+i*.1)*m.GAIN)
            self.assertAlmostEqual(float(track[end-1, 0]), (.2+i*.1)*m.GAIN)
            self.assertFalse(track[end:b*1600].any())

    def test_no_language_fanout_or_native_promotion(self):
        v19 = m.PLAN.with_name("native416_authoritative_longform_review_hub_v19_20261212.json")
        group, = m.load(v19)["append_groups"]
        self.assertEqual([x["edition"] for x in group["media"]], ["none"])
        self.assertEqual(group["content_type"], "gameplay_effect")
        self.assertEqual(group["event_container_count"], 6)
        self.assertEqual(group["unique_complete_presentation_count"], 3)
        media = group["media"]
        _, _, edits = m.compose(sources(), sounds())
        record = dict(schema="ac4913_countdown_v1", family="ac4913", media=media, audio_profile="no_bgm",
                      human_playback_required=True, publication_approved=False, native_presentation_approved=False,
                      strict_no_bgm=True, status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED",
                      checks=dict(clock=dict(max_pts_error_samples=0, internal_duration_errors=0, single_tick_packets=0,
                                             end_error_samples=0),
                                  stereo_cosine=[1, 1], mae_max=1, mae_mean=.1,
                                  source_lags={str(k): dict(lag=0, cosine=1) for k in m.SE_LENGTHS}),
                      evidence=dict(plan_sha256=m.PLAN_SHA, group_sha256=m.GROUP_SHA, device_sample_proven=False,
                                    yuv_sha256={i: str(i) for i in range(7)}, common_split_sample=192000, edits=edits,
                                    cells=[dict(event=name, visual_alias_of=m.EVENTS[i-1] if i%2 else None)
                                           for i, name in enumerate(m.EVENTS)],
                                    cues=[dict(parent=int(r["parent_request_id"]), leaf=int(r["leaf_request_id"]),
                                               sid=int(r["leaf_sound_code"]), ms=int(r["start_ms"]),
                                               included=j%3 != 2, bus="BGM" if j%3 == 2 else "SE")
                                          for j, r in enumerate(linked())]))
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/"test.json"
            def verify(payload):
                m.write_json(path, payload)
                bound = dict(group, evidence=dict(group["evidence"], path=str(path), sha256=m.file_sha256(path)))
                return hub._validate_evidence(bound, media)
            self.assertEqual(verify(record)["kind"], m.KIND)
            for patch in (lambda r: r.update(native_presentation_approved=True),
                          lambda r: r["evidence"]["cues"][2].update(included=True),
                          lambda r: r["evidence"]["edits"][0].update(lp_tail=0),
                          lambda r: r["checks"]["source_lags"]["8700"].update(lag=1),
                          lambda r: r["evidence"]["cells"][1].update(visual_alias_of=None)):
                altered = deepcopy(record)
                patch(altered)
                with self.assertRaises(hub.ReviewHubError):
                    verify(altered)
