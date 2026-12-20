from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import build_ac0931_six_intros as old
from tools.frida_runtime_probe import edl_mix_audit_v615 as audio
from tools.frida_runtime_probe import material_review_v614 as hub
from tools.frida_runtime_probe import material_supplement_v613 as m
from tools.frida_runtime_probe import numbered_story_policy as policy
from tools.frida_runtime_probe import material_comparison_v616 as compare
from tools.frida_runtime_probe import material_current_v617 as current


class CatalogTests(unittest.TestCase):
    def test_owner_decision_and_format_are_distinct(self):
        for f in ["ac0931", "ac7112", "ac7113", "ac7114", "ac7115", "ac7116", "ac7117"]:
            with self.assertRaisesRegex(ValueError, policy.TV_HOLD):
                policy.require_schedulable(f, intro_and_inset=False)
        with self.assertRaisesRegex(ValueError, policy.DEFERRED):
            policy.require_schedulable("other", title_card="STORY 9", intro_and_inset=True)
        for f in ("ac7118", "ac0908", "ac1102"):
            policy.require_schedulable(f)
        with self.assertRaisesRegex(ValueError, policy.TV_HOLD):
            old.run(None, "save")
        with self.assertRaisesRegex(ValueError, policy.TV_HOLD):
            old.build(None, None, True)

    def test_no_quarantine_or_audience_rights(self):
        for f in ["ac6003", "ac6004", "ac6005", "ac0921", "ac4901", "ac7204", "ac0915"]:
            with self.assertRaises(ValueError):
                m.scope(f, "AUDIENCE_CODE_AUDIT")
        for state in ("QUARANTINED", "HOLD", "MAIN_REVIEW"):
            with self.assertRaises(ValueError):
                m.scope("ac0916", state)
        m.scope("ac0916", "CLASSIFICATION_PENDING")

    def test_no_unbound_or_duplicate_admission(self):
        x = dict(owner="ac2101", name="a", mp4_sha256="hash", events="")
        self.assertEqual(m.reason(x, {}, {}), "NO_PLACEMENT")
        x["events"] = "ac2201_001"
        self.assertEqual(m.reason(x, {}, {"ac2101_001"}), "CROSS_FAMILY_ONLY")
        self.assertEqual(m.reason(x, {"hash": "U144"}, {}), "ALREADY_CATALOGUED:U144")
        self.assertTrue(m.reason(dict(x, owner="ac7211"), {}, {"ac2201_001"}))

    def test_placement_clock_not_file_number(self):
        a = [dict(identity=i, event_rank=2, first=t, order=0, name=str(i))
             for i, t in [(239, 0), (240, 211), (241, 91)]]
        self.assertEqual([x["identity"] for x in m.ranks("ac5102", a)], [239, 241, 240])
        with self.assertRaises(ValueError):
            m.ranks("ac0916", [])

    def test_same_colour_retains_different_alpha(self):
        clips = [dict(owner="ac0504", identity=i, frames=20, alpha_sha256=f"alpha{i}") for i in [1, 2]]
        scans = {i: dict(frame_sequence="same", payload_sequence=f"encoded{i}", source_audio="absent")
                 for i in [1, 2]}
        self.assertEqual(m.dedup(clips, scans), {"ac0504": 20})
        self.assertEqual(clips[1]["canonical"], 1)
        self.assertTrue(clips[1]["alpha_distinct"])
        self.assertEqual(clips[1]["end_exclusive"], 20)

    def test_exact_grid_and_rational_time(self):
        m.grid([0, 1024, 512], 3)
        for pts in ([0, 1023, 512], [0, 512, 512], [0, 512]):
            with self.assertRaises(ValueError):
                m.grid(pts, 3)
        text = m.cuts([dict(path="file.mp4", start_frame=i, end_exclusive=i+1) for i in range(30)])
        durations = [int(x.split(".")[-1]) for x in text.splitlines() if x.startswith("duration")]
        self.assertEqual(sum(durations), 1000000)
        with self.assertRaises(ValueError):
            m.cuts([dict(path="bad'\npath.mp4")])

    def test_packet_frame_and_pts_are_independent(self):
        parts = [dict(name="clip", identity=1, start_frame=0, end_exclusive=2, frames=2)]
        source = dict(pts=[0, 512], images=[1, 2], packets=["a", "b"])
        m.verify_cuts(source, parts, {1: source})
        for item in source:
            with self.assertRaises(ValueError):
                m.verify_cuts({**source, item: source[item][::-1]}, parts, {1: source})

    def test_reject_unknown_nonzero_or_empty_audio(self):
        with patch.object(m, "run", return_value=b"\0\0"):
            m.audio_silent("ok")
        for value in (b"", b"\0\1"):
            with patch.object(m, "run", return_value=value), self.assertRaises(ValueError):
                m.audio_silent("fail")

    def test_legacy_gate(self):
        mdata = dict(collection=next(iter(hub.SETS)), technical_qa_status="passed", visual_only_output=True,
                     direct_stream_copy=True, embedded_audio_dropped=False, errors=[], audible_status="not_applicable",
                     unknown_audio_count=0, role_voice_audio_count=0, non_dialogue_audio_count=0,
                     video_signature=dict(width=416, height=232), sources=[dict(order=1)])
        self.assertEqual(hub.eligible(mdata), (416, 232))
        for change in (dict(embedded_audio_dropped=True), dict(unknown_audio_count=1), dict(role_voice_audio_count=1),
                       dict(collection="unlisted"), dict(video_signature=dict(width=512, height=288))):
            with self.assertRaises(ValueError):
                hub.eligible({**mdata, **change})

    def test_only_one_material_version(self):
        def row(name):
            return hub.record(name, "ac7118", "", 30, "HASH", "old", (416, 232), "hardlink", "file")
        self.assertEqual(row("角色资料.mp4")["时长"], "00:01.000")
        for name in ("bad__none.mp4", "bad__JA.mp4", "bad__zh.mp4", "STORY7.mp4", "../bad.mp4"):
            with self.assertRaises(ValueError):
                row(name)

    def test_hash_binding(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "evidence"
            p.write_bytes(b"first")
            digest = m.sha(p)
            p.write_bytes(b"next")
            with self.assertRaises(ValueError):
                m.check(p, digest)

    def test_float_headroom_is_not_ducking(self):
        self.assertEqual(audio.peak_gain(0), 1)
        self.assertEqual(audio.peak_gain(2), 0.4)
        signal = np.ones(10)
        self.assertEqual(audio.page_delta(signal, 2 * signal), 6.021)
        self.assertEqual(audio.page_delta(0.4 * signal, 0.8 * signal), 6.021)
        self.assertIsNone(audio.page_delta(signal, signal*0))
        with self.assertRaises(ValueError):
            audio.page_delta(signal*0, signal)

    def test_srt_cut_and_text(self):
        srt = "1\n00:00:00,033 --> 00:00:01,066\n黑江：环同学"
        page = dict(first="1", end="32", zh="黑江：环同学", human_approved="False")
        audio.check_srt(srt, [page], "zh")
        for bad in (srt[:-1], srt.replace("066", "067")):
            with self.assertRaises(ValueError):
                audio.check_srt(bad, [page], "zh")

    def test_compare_segment_not_name(self):
        x = dict(id="P1", dims="416x232/yuv420p", frames=20, frame_sequence="a")
        y = dict(x, id="P2")
        self.assertEqual(compare.shared([x, y]), [[x, y]])
        for field in (dict(dims="192x320/yuv420p"), dict(frames=1), dict(frame_sequence="b")):
            self.assertFalse(compare.shared([x, {**y, **field}]))

    def test_retained_decode_order_and_exact_clock(self):
        new = [dict(pts=t, dts=(i-3)*512, duration=512, flags="K" if i == 0 else "-",
                    data_hash=str(i)) for i, t in enumerate([0, 1024, 512])]
        before = [dict(p, pts=p["pts"]-i*5, dts=p["dts"]-i*5) for i, p in enumerate(new)]
        current.check_clock(before, new)
        for item in (dict(duration=500), dict(pts=1023), dict(dts=12), dict(data_hash="changed"), dict(flags="K")):
            with self.assertRaises(ValueError):
                current.check_clock(before, [new[0], {**new[1], **item}, new[2]])


if __name__ == "__main__":
    unittest.main()
