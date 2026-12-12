import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.frida_runtime_probe import render_event_manifest as renderer
from tools.frida_runtime_probe.composition_contract import composition_contract_projection


def schedule(overlay, *, start=2000, count=261, n=200):
    rows = [dict(role="background", start_ms=t, dgm_name=str(i))
            for i, t in enumerate((0, 2033, 4033))]
    rows.append(dict(role=overlay, start_ms=start, dgm_name="3"))
    plan = dict(clips=rows, extension_policy="hold_last_frame")
    info = {}
    for i, frames in enumerate((61, 60, 5, n)):
        stream = dict(codec_type="video", r_frame_rate="30/1", nb_frames=str(frames))
        probe = dict(streams=[stream], format=dict(duration=str(frames/30)))
        info[str(i)] = (Path(str(i)), probe)
    return renderer.timed_overlay_graph(plan, info, "30/1", 16, 16, count, round(count*1000/30), "gbrp")


def native_marker_sequence():
    # 61+60+5 held for 261 frames; use a single channel as a frame counter.
    _, graph = schedule("screen_overlay")
    for i, n in enumerate((61, 60, 5, 200)):
        source = f"nullsrc=size=16x16:rate=30,trim=end_frame={n},format=gbrp,"
        signal = "N+1" if i == 3 else "0"
        source += f"geq=r='{signal}':g='0':b='0',settb=1/15360,setpts=N*512,"
        graph = [part.replace(f"[{i}:v:0]", source) for part in graph]
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-filter_complex", ";".join(graph),
           "-map", "[v]", "-fps_mode", "passthrough", "-pix_fmt", "gbrp", "-f", "rawvideo", "-"]
    return list(subprocess.check_output(cmd, timeout=15)[512::768])


class LayerClockTests(unittest.TestCase):
    def test_integer_clock_and_unrounded_nominal_pts(self):
        self.assertEqual(renderer.frame_at_ms(6066, "30/1"), 182)
        self.assertEqual(renderer.frame_at_ms(4033, "30"), 121)
        self.assertEqual(renderer.layer_clock("30000/1001", 42), "settb=1001/30000,setpts=N+42")
        for rate, start in (("0", 0), ("30", -1)):
            with self.assertRaises(ValueError):
                renderer.layer_clock(rate, start)

    def test_loop_overlay_same_domain_and_half_open_stop(self):
        inputs, filters = schedule("loop_screen_overlay", start=4033, n=5)
        self.assertIn("-stream_loop", inputs)
        graph = ";".join(filters)
        self.assertIn("concat=n=3:v=1:a=0,settb=1/30,setpts=N+0", graph)
        self.assertIn("trim=end_frame=140,format=gbrp,settb=1/30,setpts=N+121", graph)
        self.assertIn("eof_action=pass:repeatlast=0", graph)
        self.assertNotIn("between(t,", graph)

    def test_empty_interval_fails(self):
        with self.assertRaisesRegex(ValueError, "no complete native frames"):
            schedule("loop_screen_overlay", start=8700)
        with self.assertRaisesRegex(ValueError, "frame count"):
            schedule("screen_overlay", n=0)

    def test_do_not_regularize_missing_tick_or_arbitrary_phase(self):
        path = Path("sample.mp4")
        info = dict(streams=[dict(codec_type="video", nb_frames=10)])
        with patch.object(renderer, "probe_video_timeline") as timeline:
            for bad in (dict(first_pts="0/1", frame_count=9), dict(first_pts="1/30", frame_count=10)):
                timeline.return_value = bad
                with self.assertRaisesRegex(ValueError, "zero-based"):
                    renderer.verify_layer_input(path, info, "30", "ffprobe")
            timeline.side_effect = RuntimeError("VFR")
            with self.assertRaisesRegex(RuntimeError, "VFR"):
                renderer.verify_layer_input(path, info, "30", "ffprobe")

    def test_old_artifact_not_reusable_by_new_contract(self):
        m = dict(video_composition_model="timed_full_frame_layers",
                 composition_plan=dict(clips=[dict(role="background")]))
        self.assertNotIn("layer_clock", composition_contract_projection(m))
        m["composition_plan"]["clips"].append(dict(role="screen_overlay"))
        self.assertEqual(composition_contract_projection(m)["layer_clock"], "native_cfr_integer_pts_half_open_v1")
        self.assertNotIn("layer_clock", m)

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
    def test_frame_counter_passes_once_without_repeat_or_end_leak(self):
        self.assertEqual(native_marker_sequence(), [0]*60 + list(range(1, 201)) + [0])

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
    def test_nonzero_inexact_millisecond_start_and_multiple_layers(self):
        graph = ["nullsrc=s=16x16:r=30,trim=end_frame=11,format=gbrp,geq=r=0:g=0:b=0,"
                 "settb=1/30,setpts=N[base0]"]
        for j, start in enumerate((67, 167)):
            graph.append(f"nullsrc=s=16x16:r=30,trim=end_frame=6,format=gbrp,"
                         f"geq=r='N+{1+10*j}':g=0:b=0[fg{j}]")
            first = renderer.frame_at_ms(start, "30/1")
            graph.extend(renderer.overlay_filters(source=f"fg{j}", base=f"base{j}", output=f"base{j+1}",
                                                  row={}, first=first, end=first+3, rate="30/1",
                                                  width=16, height=16))
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-filter_complex", ";".join(graph),
               "-map", "[base2]", "-fps_mode", "passthrough", "-pix_fmt", "gbrp", "-f", "rawvideo", "-"]
        self.assertEqual(list(subprocess.check_output(cmd, timeout=15)[512::768]),
                         [0, 0, 1, 2, 3, 11, 12, 13, 0, 0, 0])


if __name__ == "__main__":
    unittest.main()
