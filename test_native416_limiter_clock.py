import shutil
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import build_independent_scene_release as scene
from tools.frida_runtime_probe import audit_native416_limiter_release as release
from tools.frida_runtime_probe import build_native416_authoritative_longform_review_hub as hub
from tools.frida_runtime_probe import repair_native416_limiter_clock as fix


class SignalTests(unittest.TestCase):
    def test_lag_after_subtracting_other_layers_and_silent_left_channel(self):
        random = np.random.default_rng(137)
        stem = np.zeros((3000, 2), "<f4")
        stem[:, 1] = random.normal(0, .05, len(stem))
        other = random.normal(0, .14, (9000, 2)).astype("<f4")
        reference = other.copy()
        reference[3000:6000] += stem*.6
        good = release.measure(stem, reference, reference, 3000, .6)
        self.assertEqual((good["lag"], good["observation"]), (0, "aligned"))
        other[3239:6239] += stem*.6
        late = release.measure(stem, reference, other, 3000, .6)
        self.assertEqual((late["lag"], late["observation"]), (239, "review"))
        self.assertEqual(release.measure(stem*0, reference, reference, 3000, .6)["observation"], "silent_source")
        with self.assertRaises(ValueError):
            release.measure(stem, reference, reference, 6010, .6)

    def test_float_silence_and_invalid_readings(self):
        log = "Number of NaNs: 0\nNumber of Infs: 0\nPeak level dB: "
        self.assertEqual(scene.float_peak_db(log + "-inf"), float("-inf"))
        self.assertEqual(scene.float_peak_db(log + "-3.12"), -3.12)
        for value in ("", log + "0", log + "nan", log + "inf", log + "0.1", (log + "-1\n") * 2,
                      log.replace(": 0", ": 1") + "-3", log.replace("Infs: 0", "Infs: 1") + "-5"):
            with self.subTest(value=value), self.assertRaises((RuntimeError, ValueError)):
                scene.float_peak_db(value)

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg")
    def test_float_overshoot_hidden_by_s16(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder)/"loud.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", "48000", "-ac", "2",
                            "-i", "-", "-c:a", "pcm_f32le", str(src)],
                           input=np.full((4096, 2), 1.25, "<f4").tobytes(), check=True)
            with self.assertRaisesRegex(RuntimeError, "full scale"):
                scene.volume_audit(src, "ffmpeg")

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg")
    def test_limiter_preserves_impulse_position_and_leaves_headroom(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dest = Path(folder)/"test.wav", Path(folder)/"out.pcm"
            data = np.zeros((4096, 2), "<i2")
            data[257] = 31600
            data[-2] = 8192
            with wave.open(str(src), "wb") as f:
                f.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
                f.writeframes(data.tobytes())
            event = dict(event="example", audio_layers=[dict(path=src, start_ms=0)], presentation_samples=len(data))
            scene.build_event_pcm(event, output=dest, ffmpeg="ffmpeg")
            out = np.fromfile(dest, "<f4").reshape(-1, 2)
            self.assertEqual(len(out), len(data))
            self.assertEqual(np.flatnonzero(out[:, 0]).tolist(), [257, len(data)-2])
            self.assertAlmostEqual(float(out.max()), .8, places=5)


class LimiterTests(unittest.TestCase):
    def setUp(self):
        self.event = "ac7206_001"
        self.cue = dict(request_id="5321", start_ms=33, source="z2d_req_sound",
                        event_global_start_resolved=True, event_global_start_frame=1,
                        ogg_name="snd_20215_bank08_ogg_03637.ogg", z2d_name="child",
                        timing_scope="event_global_exact_parent_scene_and_motion_key")
        self.host = dict(host="child", predicted_frame=1, sound_id=20215, bus="VOICE")

    def test_parent_frame_not_rounded_milliseconds(self):
        voices = {(self.event, "5321"): self.host}
        self.assertEqual(fix.onset(self.event, self.cue, voices, {}), (1600, "parent_frame"))
        for change in (dict(start_ms=34), dict(event_global_start_resolved=False), dict(callback_exec_frame=1),
                       dict(event_global_start_frame=2), dict(event_global_start_frame=True), dict(z2d_name="other"),
                       dict(timing_scope="exact_gdb_child_frame_callback_frame_and_official_ogg")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                fix.onset(self.event, dict(self.cue, **change), voices, {})

    def test_runtime_has_its_own_clock(self):
        event = "ac1103_013"
        cue = dict(self.cue, start_ms=154, evidence="official_runtime_capture")
        runtime = {"5321": dict(relative_ms=154, ogg_name=cue["ogg_name"])}
        self.assertEqual(fix.onset(event, cue, {(event, "5321"): self.host}, runtime), (7392, "runtime_ms"))
        with self.assertRaises(ValueError):
            fix.onset(event, dict(cue, start_ms=155), {(event, "5321"): self.host}, runtime)
        with self.assertRaises(ValueError):
            fix.onset(event, dict(cue, source="event_audio_component", request_id="229"),
                      {}, {"229": runtime["5321"]})

    def test_no_unverified_trimming(self):
        pcm = np.zeros((100, 2), "<f4")
        self.assertEqual(fix.bounded_length("ac7205_009", "10393", "SE", 73, pcm)[0], 73)
        pcm[-1] = .00001
        self.assertEqual(fix.bounded_length(self.event, "10404", "SE", 99, pcm)[0], 99)
        for req, bus, size in (("10404", "VOICE", 99), ("10404", "SE", 98), ("other", "SE", 99)):
            with self.assertRaises(ValueError):
                fix.bounded_length(self.event, req, bus, size, pcm)
        pcm[-1] = .001
        with self.assertRaises(ValueError):
            fix.bounded_length(self.event, "10404", "SE", 99, pcm)

    def test_recover_only_proven_vorbis_tail(self):
        data = np.arange(516, dtype="<f4").reshape(-1, 2)
        with patch.object(fix, "audio", return_value=data[128:130]), patch.object(fix, "ff", return_value=data.tobytes()):
            sound, delta = fix.source_wave(Path("example.ogg"), 130)
            self.assertEqual(delta, -128)
            np.testing.assert_array_equal(sound, data[128:])
            with self.assertRaisesRegex(ValueError, "unexpected Vorbis"):
                fix.source_wave(Path("example.ogg"), 129)
            with patch.object(fix, "ff", return_value=data[::-1].tobytes()), self.assertRaisesRegex(ValueError, "priming"):
                fix.source_wave(Path("example.ogg"), 130)

    def test_release_scope_and_rejected_downgrades(self):
        base = hub.read_plan(fix.mix.V20)
        plan = hub.read_plan(fix.PLAN)
        self.assertEqual((len(plan["groups"]), sum(len(g["media"]) for g in plan["groups"])), (35, 79))
        pairs = list(zip(base["groups"], plan["groups"], strict=True))
        self.assertEqual({g["family"] for old, g in pairs if old != g}, set(fix.TARGETS))
        self.assertEqual(set(fix.TRACES), set(fix.TARGETS))
        self.assertEqual(tuple(map(sum, zip(*fix.TARGETS.values())))[1:], (98, 145, 175, 13))
        for old, g in pairs:
            if g["family"] in fix.TARGETS:
                self.assertEqual(g["evidence"]["kind"], fix.KIND)
                self.assertEqual([m["edition"] for m in g["media"]], ["none", "ja", "zh"])
                self.assertTrue(all(a["sha256"] != b["sha256"] for a, b in zip(old["media"], g["media"])))
        for family, message in (("ac1102", "v316"), ("ac6007", "v312")):
            changed = hub.read_plan(fix.PLAN)
            next(g for g in changed["groups"] if g["family"] == family)["evidence"]["kind"] = "legacy"
            with self.assertRaisesRegex(hub.ReviewHubError, message):
                hub._check_bus_screen(changed, "")


if __name__ == "__main__":
    unittest.main()
