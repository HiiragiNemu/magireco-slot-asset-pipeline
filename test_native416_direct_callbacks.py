from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_native416_parent_callbacks as callbacks
from tools.frida_runtime_probe import audit_native416_review_voice_grid as grid
from tools.frida_runtime_probe import map_native416_shutter_events as shutters
from tools.frida_runtime_probe import repair_ac0908_premia_voice as premia
from tools.frida_runtime_probe import build_native416_authoritative_longform_review_hub as hub
from tools.frida_runtime_probe.measure_native416_overlap_audio import match_position
from tools.frida_runtime_probe.verify_native416_voice_coverage import isolate_bear


def blob(name, fields, count=1):
    label = name.encode("ascii")+b"\0"
    prefix = struct.pack("<IB", 20, len(label))+label
    return (prefix + bytes(-len(prefix) % 4) + bytes(300)
            + struct.pack("<6I7f3B", 0, 0, 6, 0xb0102, 0, count, *fields, 0, 2, 0))


class CallbackTiming(unittest.TestCase):
    def test_silent_tail_cannot_beat_real_alignment(self):
        rng = np.random.default_rng(42)
        cue = rng.normal(size=(3200, 2))
        track = np.zeros((48000, 2))
        self.assertIsNone(match_position(cue, track, 0, len(track)))
        track[400:3600] = cue
        self.assertEqual(match_position(cue, track, 0, len(track)), dict(lag=400, cosine=1.))
        track[:6000] += 10*rng.normal(size=(6000, 2))
        score = match_position(cue, track, 0, len(track))
        self.assertLessEqual(abs(score["cosine"]), 1)
        self.assertLess(score["lag"], 6000)

    def test_overlapping_bear_voices(self):
        rng = np.random.default_rng(42)
        sources = {i: rng.normal(size=(4800, 2)) for i in ("4094", "4358")}
        doc = {"event_manifests": {"event": {"retained_audio": [
            dict(request_id=k, start_ms=0) for k in sources]}}}
        mix = sources["4094"]*.1+sources["4358"]*2
        self.assertEqual(isolate_bear(mix, "4094", "event", doc, sources)["cosine"], 1.)
        self.assertEqual(isolate_bear(sources["4358"], "4094", "event", doc, sources)["cosine"], 0.)

    def test_review_delta_does_not_inflate_group_count(self):
        new = hub.read_plan(premia.BASE_PLAN.with_name(premia.BASE_PLAN.name.replace("v16", "v17")))
        prior = hub.read_plan(premia.BASE_PLAN)
        self.assertEqual(new["expected_group_count"], 34)
        self.assertEqual(new["expected_edition_file_count"], 78)
        self.assertEqual([x["family"] for x, y in zip(prior["groups"], new["groups"], strict=True)
                          if x != y], ["ac0908"])
        self.assertEqual(new["groups"][-1]["family"], "ac4001")

    def test_inline_legacy_and_parent_clocks(self):
        for number, old, start, end, extra, state in [
            (5843, "0.0", 29, 137, -1, "DIFFERENT_START"),
            (3260, "", 124, 160, 0, "RECOVERED_KEY"),
            (5409, "0.0", 96, 195, -1, "DIFFERENT_START"),
            (4314, "1.0", 1, 90, 0, "SAME_START"),
        ]:
            name = f"host_{number}.z2d"
            values = [start, end, start, start+29, start, start+29, extra]
            key = callbacks.motion_key(blob(name, values), name, 30)
            self.assertEqual(key["fields"], values)
            self.assertEqual(callbacks.comparison(old, key), state)

    def test_zero_count_is_not_frame_zero(self):
        name = "cap.z2d"
        values = [0, 29, 0, 29, 0, 29, -1]
        self.assertIsNone(callbacks.motion_key(blob(name, values, 0), name, 30))
        self.assertEqual(callbacks.comparison("", None), "NO_INLINE_KEY")
        with self.assertRaises(ValueError):
            callbacks.motion_key(blob(name, values, 2), name, 30)

    def test_no_float_search_or_non_unique_host(self):
        name = "cap.z2d"
        values = [6, 35, 6, 35, 6, 35, -1]
        data = blob(name, values)
        for bad in (data+data, data[:-35], data[:10]+bytes(4)+data[10:],
                    blob(name, [0, 35, 6, 35, 6, 35, -1])):
            with self.assertRaises(ValueError):
                callbacks.motion_key(bad, name, 30)
        with self.assertRaises(ValueError):
            callbacks.motion_key(data, name, 31)

    def test_sidecar_clock(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/"s.srt"
            src.write_text("1\n00:01:48,100 --> 00:01:50,056\nvoice\n", encoding="utf-8-sig")
            self.assertEqual(grid.subtitle_clock(src), [(108100, 110056)])

    def test_shutter_bus_and_missing_second(self):
        components = [dict(request=str(r), sound_id=str(s), start_ms=str(ms), bus=bus,
                           family="ac0908", event="ac0908_010", event_key="example", parent_request="464")
                      for r, s, ms, bus in shutters.contract(464)]
        self.assertEqual(len(shutters.event_sets(components)), 1)
        for bad in (components[:-1], components+components[:1], components[1:]):
            with self.assertRaises(ValueError):
                shutters.event_sets(bad)
        components[-1]["bus"] = "SE"
        with self.assertRaises(ValueError):
            shutters.event_sets(components)

    def test_premia_host(self):
        cue = dict(event=premia.EVENT, host=premia.HOST, request="3511", sound_id=16784,
                   bus="VOICE", predicted_frame=6,
                   motion=dict(fields=[6, 35, 6, 35, 6, 35, -1], flags=[0, 1, 1]))
        node = dict(type=20, children=[], name=premia.HOST+".z2d", advance_enabled=1, calc_enabled=1,
                    time_remap_pointer=None, motions=[dict(is_z2d_motion=True,
                    keys=[dict(floats=cue["motion"]["fields"], flags=[0, 1, 1])])])
        cut = dict(cut_name=premia.EVENT, nodes=[node], cut_start_frame=0, cut_end_frame=179, instance_offset_frames=0)
        event = dict(status="captured", value=dict(event_code="0x5756553949315274", group_name="ac0908",
                                                  scenes=[dict(cuts=[cut])]))
        premia.verify_parent(event, cue)
        for key, value in (("predicted_frame", 0), ("bus", "BGM"), ("request", "426")):
            with self.assertRaises(ValueError):
                premia.verify_parent(event, cue | {key: value})
        cut["instance_offset_frames"] = 1
        with self.assertRaises(ValueError):
            premia.verify_parent(event, cue)

    def test_exact_mix_window(self):
        with patch.multiple(premia, START=16, END=288016, VOICE=9616):
            pcm = np.ones((288020, 2), dtype="f4")
            s = np.full((183999, 2), .2, dtype="f4")
            v = np.full((93865, 2), .4, dtype="f4")
            premia.splice(pcm, s, v, .5)
            self.assertTrue(np.all(pcm[:16] == 1) and np.all(pcm[288016:] == 1))
            self.assertAlmostEqual(float(pcm[9615, 0]), .1)
            self.assertAlmostEqual(float(pcm[9616, 0]), .3)
            self.assertAlmostEqual(float(pcm[9616+93865, 0]), .1)
            self.assertEqual(float(pcm[184015, 0]), 0.)
            with self.assertRaises(ValueError):
                premia.splice(pcm, s, v[1:], .5)

    def test_block_prior_mix(self):
        with self.assertRaisesRegex(hub.ReviewHubError, "req3511"):
            hub._check_bus_screen(dict(release_id="retired", groups=[
                dict(family="ac0908", evidence=dict(kind="sample_clock_revision"))]), "")
