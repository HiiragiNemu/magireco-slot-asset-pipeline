import json
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import repair_ac0005_title_coverage as edit


class AdjustmentTests(unittest.TestCase):
    def test_draw_list_order_and_bounds(self):
        a, b, logo = edit.BASE, edit.SECOND, edit.LABEL
        raw = dict(no_event_playback_requested=True, events={})
        draw = dict(events={})
        ev, hosts, slots = [], [], []
        for i, event in enumerate((a, b)):
            names = [a, logo] if not i else [a]
            ev.append(dict(event=event, routes=f"{i}:0", code=hex(i), control="", secondary="", overlays=""))
            draw["events"][event] = dict(effective_draw_order=[k+".z2d" for k in names])
            node = dict(draw_vector_count=0, child_array_order=[dict(type=20, name=k+".z2d") for k in names])
            raw["events"][event] = dict(event_code=hex(i), layer_nodes=[node])
            for j, name in enumerate(names):
                n = 100 if j else 1680
                hosts.append(dict(host=name, event=event, start="0", cut_offset="0", cut_frames="1200",
                                  calls="0", loop="0", role="primary", frames=str(n),
                                  fields=json.dumps([0, n-1]*3+[-1]), flags=json.dumps([0, 2, 1-j])))
                slots.append(dict(host=name, event=event, identity=f"main:{12+j}", order=str(j),
                                  renderer_state="1", opacity="1.0", element=hex(0x70000000+j*4),
                                  native_xywh=json.dumps([42, 23, 333, 186] if j else [0, 0, 416, 232])))
        edit.layout(ev, hosts, slots, raw, draw)
        for obj, key, drift in ((ev[0], "routes", "1:0"), (hosts[1], "calls", "1"), (hosts[0], "cut_frames", "1680"),
                                (slots[1], "native_xywh", "[0,0,416,232]"), (slots[1], "order", "0"),
                                (slots[2], "opacity", "0.0")):
            before, obj[key] = obj[key], drift
            with self.assertRaises(ValueError):
                edit.layout(ev, hosts, slots, raw, draw)
            obj[key] = before
        draw["events"][a]["effective_draw_order"].reverse()
        with self.assertRaises(ValueError):
            edit.layout(ev, hosts, slots, raw, draw)

    def test_chapter_mapping_is_not_only_timestamps(self):
        chapters = [dict(start_time=str(a/30), end_time=str(b/30), tags=dict(title=name))
                    for a, b, name in edit.CHAPTERS]
        edit.verify_chapters(chapters)
        for change in (dict(tags=dict(title="")), dict(start_time="0"), dict(end_time="43.30")):
            with self.assertRaises(ValueError):
                edit.verify_chapters([chapters[0], dict(chapters[1], **change), chapters[2]])

    def test_alpha_luma_and_collapsed_frame_gates(self):
        frame = np.zeros((1, edit.Y*3//2), dtype=np.uint8)
        reference = frame.copy()
        mask = np.zeros((1, 186, 333), dtype=np.uint8)
        mask[:, :100] = 255
        mask[:, 100:120] = 128
        section = dict(peak=.2, yuv_mean=.4, ambiguous=0, max_collapsed_step=0)
        good = edit.diagnostics(frame, reference, mask)
        edit.verify_quality(good, [section]*3, 1780)
        edit.region(reference[:, :edit.Y].reshape(1, edit.H, edit.W))[mask == 0] = 130
        bad = edit.diagnostics(frame, reference, mask)
        self.assertEqual(bad["clear"]["mae"], 130)
        for zones, count in ((good, 1779), (bad, 1780)):
            with self.assertRaises(ValueError):
                edit.verify_quality(zones, [section]*3, count)

    @patch.object(edit.se, "check_audio", return_value={})
    def test_trailing_sound_fails_even_beyond_old_duration(self, _):
        samples = np.zeros((edit.N*1600, 2), np.float32)
        self.assertEqual(edit.check_sound(None, samples)["trailing_peak"], 0)
        samples[-100, 1] = .05
        with self.assertRaises(ValueError):
            edit.check_sound(None, samples)
        with self.assertRaises(ValueError):
            edit.check_sound(None, samples[:-1])

    @staticmethod
    def rows():
        return [dict(group=i, family="ac0005" if i == 33 else f"ac{8500+i}",
                     title=f"场景{i}", edition="none", automatic_qa="PASSED", audio_profile="no_bgm",
                     human_status="HUMAN_PLAYBACK_REQUIRED", publish_status="DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES",
                     review_file=str(Path.cwd()/f"{i}.mp4"), sha256=f"{i:064X}",
                     frame_count=str(1300 if i == 33 else 74416-1300-23 if i == 4 else 1))
                for i in range(1, 36) if i not in edit.watch.HOLD]

    @patch.object(edit.watch.gate, "history_hold", return_value=None)
    def test_only_one_pointer_changes(self, _):
        q = self.rows()
        target = Path.cwd()/edit.NAME
        proof = dict(sha256="A"*64, media={"probe_sha256": "C"*64})
        new, delta, playlist = edit.revise(q, [], [], target, Path("proof"), "B"*64, proof)
        self.assertEqual([x["group"] for x, y in zip(new, q) if x != y], [33])
        self.assertEqual(playlist.count(b"#EXTINF:"), 25)
        self.assertEqual(delta[0]["frame_delta"], 480)
        self.assertFalse(delta[0]["approval"] or delta[0]["publish"])
        self.assertEqual(sum(int(x["frame_count"]) for x in new), 74896)
        with self.assertRaises(ValueError):
            edit.revise(q, [{"sha256": proof["sha256"]}], [], target, Path("proof"), "B"*64, proof)
        for key, value in (("human_status", "APPROVED"), ("family", "ac6004"), ("edition", "ja"),
                           ("audio_profile", "with_bgm"), ("frame_count", "1780")):
            bad = [dict(x, **{key: value}) if x["group"] == 33 else x for x in q]
            with self.assertRaises(ValueError):
                edit.revise(bad, [], [], target, Path("proof"), "B"*64, proof)


if __name__ == "__main__":
    unittest.main()
