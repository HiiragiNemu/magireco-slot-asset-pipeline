import io
import struct
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from tools.frida_runtime_probe import audit_native416_alias_and_tail_scope as scope
from tools.frida_runtime_probe import audit_native416_continuation_coverage as captions
from tools.frida_runtime_probe import audit_native416_quarantined_edits as held
from tools.frida_runtime_probe import audit_native416_scene_clocks as clocks
from tools.frida_runtime_probe import audit_native416_secondary_audio as audio
from tools.frida_runtime_probe import verify_slot_adb_display as device
from tools.frida_runtime_probe import verify_slot_idle_sequence as idle


class IdleSequenceTests(unittest.TestCase):
    def test_order_flips_repeats_and_ignored_reels(self):
        random = np.random.default_rng(13)
        video = random.integers(0, 256, (128, 64, 80), dtype="u1")
        observed = video[7:107:8].copy()
        observed[:, 31:] = 0
        good = idle.compare(observed, video)
        self.assertEqual(good["reference_frame_zero_based"], list(range(7, 107, 8)))
        self.assertEqual(good["outcome"], "ORDER_AND_ORIENTATION_MATCH")
        for bad in (observed[::-1], observed[:, :, ::-1], np.zeros_like(observed),
                    np.repeat(observed[0:1], 13, axis=0)):
            self.assertEqual(idle.compare(bad, video)["outcome"], "INCONCLUSIVE")
        with self.assertRaises(ValueError):
            idle.compare(observed[:3], video)


class DisplayTests(unittest.TestCase):
    def setUp(self):
        self.w = ("  Display: mDisplayId=14\n  mCurrentFocus=null\n  Display: mDisplayId=13 (organized)\n"
                  "  mCurrentFocus=Window{905788b u0 "+device.PKG+"/"+device.PKG+".SlotMainActivity}\n")
        self.d = ("    mDisplayId=13\n    mPrimaryDisplayDevice=mumuscreen012(local:700)\n"
                  "    mDisplayId=14\n    mPrimaryDisplayDevice=mumuscreen013(local:800)\n")
        self.s = ('Display 800 (HWC display 13): port=13 displayName="mumuscreen013"\n'
                  'Display 700 (HWC display 12): port=12 displayName="mumuscreen012"\n')

    def test_logical_is_not_physical_or_screen_suffix(self):
        for d in (self.d, self.d.replace("\n", "\r\n")):
            state = device.binding(self.w, d, self.s, "35147")
            self.assertEqual((state["logical"], state["physical"], state["screen"]), (13, "700", "mumuscreen012"))

    def test_refuse_guessing_or_competing_focus(self):
        for w, d, sf, pid in (
                (self.w.replace(device.PKG, "unrelated"), self.d, self.s, "2"),
                (self.w.replace("null", "Window{123 u0 other/x}"), self.d, self.s, "2"),
                (self.w, self.d.replace("mDisplayId=13", "mDisplayId=5"), self.s, "2"),
                (self.w, self.d.replace("mumuscreen013", "mumuscreen012"), self.s, "2"),
                (self.w, self.d, self.s.replace("700", "701"), "2"),
                (self.w, self.d, self.s, "1 2")):
            with self.assertRaises(ValueError):
                device.binding(w, d, sf, pid)

    def test_reject_blind_capture_and_mid_capture_switch(self):
        state = dict(physical="700")
        png = io.BytesIO()
        Image.new("RGB", (4, 4)).save(png, format="PNG")
        for after in (state, dict(physical="800")):
            with patch.object(device, "state", side_effect=[state, after]), \
                    patch.object(device, "adb", return_value=png.getvalue()) as call, self.assertRaises(ValueError):
                device.observe()
            call.assert_called_once_with("exec-out", "screencap", "-p", "-d", "700")

    def test_no_default_transport(self):
        with patch.object(device.subprocess, "check_output") as cmd:
            device.adb("shell", "pidof", device.PKG)
        self.assertEqual(cmd.call_args.args[0][:3], ["adb", "-s", "127.0.0.1:16480"])


class CensusTests(unittest.TestCase):
    @staticmethod
    def motion(delta=0, count=1, fields=(29, 58, 29, 58, 29, 58, -1), frames=30,
               digest="other", trim=0, marker=6):
        blob = bytearray(460)
        name = b"line.z2d\0"
        blob[:5+len(name)] = struct.pack("<IB", 20, len(name))+name
        pos = 336+delta
        struct.pack_into("<19I", blob, pos-76, *clocks.FOOTER, 0, marker, 0xb0102, 0)
        struct.pack_into("<I7f4B", blob, pos, count, *fields, 0, 2, 0, 0)
        return clocks.motion(blob, 5, pos+36-trim, dict(filename="line.z2d", scene_frame_count=frames), digest)

    def test_motion_requires_the_whole_channel_record(self):
        for delta in clocks.DELTA:
            layout, key, state = self.motion(delta)
            self.assertEqual((layout, key["fields"][0], state), (delta, 29, "STRUCTURAL_KEY"))
        for args in (dict(delta=36), dict(trim=1), dict(count=2), dict(marker=5),
                     dict(fields=(0, 29, 0, 29, 0, 29.5, -1)), dict(frames=31)):
            with self.assertRaises(ValueError):
                self.motion(**args)

    def test_missing_or_short_key_is_not_frame_zero(self):
        self.assertEqual(self.motion(count=0)[1:], (None, "NO_KEY"))
        args = dict(fields=(0, 59, 0, 59, 0, 59, -1), frames=64)
        with self.assertRaises(ValueError):
            self.motion(**args)
        self.assertEqual(self.motion(digest=clocks.SHORT_KEY, **args)[2], "HOLD_SPAN_MISMATCH")

    def test_named_primary_can_follow_overlay(self):
        code = int.from_bytes(b"12345678", "little")
        r = dict(base_name="f", scene_name="event", code_ascii_le="12345678", kind="4", row_index="5",
                 selector_raw="1", route_status="ok", code_hex=hex(code), event_info_index="3")
        event = dict(event_key="12345678", root="f", primary_animation="event", main_animations="CB;event",
                     main_animation_count="2", control_commands="[]", overlays="")
        items = clocks.routed_events([r, dict(r, row_index="7")], [event], {"f"})
        self.assertEqual(items["event"]["routes"], "5:1|7:1")
        self.assertEqual(items["event"]["secondary"], "CB")
        self.assertEqual(items["event"]["primary_index"], 1)
        for bad in ([dict(r, code_hex="0x1")], [r, r], [dict(r, scene_name="CB")]):
            with self.assertRaises(ValueError):
                clocks.routed_events(bad, [event], {"f"})

    def test_control_and_multiplicity(self):
        x = dict(event="x", host="layer", frame="30")
        rows = scope.fingerprint([x, x, dict(x, event="y")], "host frame")
        self.assertNotEqual(rows["x"], rows["y"])
        self.assertEqual(rows["x"].total(), 2)


class HostTests(unittest.TestCase):
    def test_merged_voices_not_silently_dropped_or_duplicated(self):
        cue = dict(voice_request_id="4058", merged_voice_request_ids=["4058", "4059"])
        self.assertEqual(captions.requests(cue), ["4058", "4059"])
        for broken in (["4058", "4058"], ["4059"], []):
            with self.assertRaises(ValueError):
                captions.requests(dict(cue, merged_voice_request_ids=broken))
        with self.assertRaises(ValueError):
            captions.requests(dict(voice_request_id=""))

    def test_shared_caption_window_does_not_collapse_speakers(self):
        with patch.object(captions.history, "link"), \
                patch.object(captions, "subtitle_clock", return_value=[(30, 60)]*3):
            clocks = captions.pair({"ja": "jp", "zh": "cn"}, {}, {"jp": "1", "cn": "2"})
            self.assertEqual(clocks[30, 60], 3)
        with patch.object(captions.history, "link"), \
                patch.object(captions, "subtitle_clock", side_effect=[[(30, 60)]*2, [(30, 60)]]):
            with self.assertRaises(ValueError):
                captions.pair({"ja": "jp", "zh": "cn"}, {}, {"jp": "1", "cn": "2"})

    def setUp(self):
        self.event = dict(family="f", event="e", code="0x12")
        self.host = dict(event="e", scene="fx", cut="c", cut_offset="85", cut_frames="120",
                         host="line", start="85", fields="[0,119]", flags="[0,2,0]", status="STRUCTURAL_KEY")
        key = dict(floats=[0, 119], flags=[0, 2, 0])
        self.node = dict(name="line.z2d", time_remap_pointer=None, children=[],
                         motions=[dict(is_z2d_motion=True, keys=[key])])
        cut = dict(cut_name="c", instance_offset_frames=85, cut_start_frame=0, cut_end_frame=119,
                   nodes=[dict(name="parent", children=[self.node])])
        self.live = dict(event_code="0x12", group_name="f", scenes=[dict(name="fx", cuts=[cut])])

    def test_same_run_key_offset_and_flags(self):
        self.assertEqual(audio.verify_host(self.event, self.host, self.live), 85)
        for patch_data in (dict(start="0"), dict(cut_offset="0"), dict(flags="[0,1,1]"), dict(scene="e")):
            with self.assertRaises(ValueError):
                audio.verify_host(self.event, dict(self.host, **patch_data), self.live)
        self.node["time_remap_pointer"] = "0x123"
        with self.assertRaises(ValueError):
            audio.verify_host(self.event, self.host, self.live)

    def test_same_event_two_destinations(self):
        m = dict(chapters=[dict(event="a"), dict(event="a")],
                 cues=[dict(request_id=123, chapter=2), dict(request_id=456, chapter=1)])
        self.assertEqual([len(c) for _, _, c in audio.positions(m, "a", "123")], [0, 1])
        self.assertEqual(audio.positions(m, "absent", "123"), [])

    def test_alias_requires_bit_identical_source_not_just_equal_duration(self):
        asset = dict(sha256="S", bus="SE", samples=2, sound_id=3126)
        a = dict(chapter=11, samples=2, destination_sample=1600)
        kept = dict(a, request_id=892, sound_id=3123, source=dict(path="one", sha256="K"), bus="SE")
        omitted = dict(kept, request_id=894, sound_id=3126, source=dict(path="two", sha256="S"))
        entry = dict(a, event="key", kept=kept, omitted=omitted)
        m = dict(exact_pcm_aliases=[entry], cues=[kept])
        with patch.object(audio.history, "link", side_effect=lambda pins, p, digest: digest):
            for same in (True, False):
                with patch.object(audio.fx, "audio", side_effect=[np.ones(2), np.full(2, 1 if same else 0)]):
                    if same:
                        self.assertTrue(audio.confirmed_alias(m, "key", 11, "894", asset, 1600, {}))
                    else:
                        with self.assertRaises(ValueError):
                            audio.confirmed_alias(m, "key", 11, "894", asset, 1600, {})

    def test_graphical_continuation_without_new_voice_has_its_own_clock(self):
        text = dict(voice_request_id="", z2d_name="host", subtitle_source="graphical_display_text",
                    event_global_start_resolved=True, timing_scope="event_global_exact_parent_scene_and_motion_key",
                    timing_override_source="evidence", start_ms=4633, end_ms=7367, event_global_start_frame=139,
                    text="line")
        hosts = [dict(host="host", start="139")]
        t = dict(start_frame=145, event="e")
        for available in (True, False):
            remaining = [(9467, 12200)] if available else []
            row, = held.caption_rows(t, dict(subtitles=[text]), hosts, remaining)
            self.assertEqual((row["start_ms"], row["in_both_srt"]), (9466, available))
            self.assertFalse(remaining)
        for change in (dict(event_global_start_resolved=False), dict(event_global_start_frame=0)):
            with self.assertRaises(ValueError):
                list(held.caption_rows(t, dict(subtitles=[dict(text, **change)]), hosts, []))

    def test_quarantined_requests_do_not_allow_bgm_or_lost_dialogue(self):
        direct = [dict(request="3260", bus="VOICE", predicted_frame=124)]
        t = dict(event="ac6004_006")
        for cues in ([], [dict(request_id="3260"), dict(request_id="225")]):
            with self.assertRaisesRegex(ValueError, "request coverage"):
                list(held.cue_rows(t, dict(runtime_event_manifest_sources=None, audio=cues),
                                   direct, [dict(bus="BGM", request="225")], [], {}, {}, None))


if __name__ == "__main__":
    unittest.main()
