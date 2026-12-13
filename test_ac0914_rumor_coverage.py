import struct
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac0914_rumor_coverage as v


class RumorCoverage(unittest.TestCase):
    def test_proven_selector_order_including_exits(self):
        rows = []
        for i in range(18):
            path = [(1, 1), (2, 2 if not i else 3)]
            if i:
                path.append((4, (19, *range(4, 17), 20, 17, 18)[i-1]))
            rows.extend(dict(row_index=str(i), selector_raw=str(j), kind="39", base_name=v.F,
                             scene_name=v.event(k)) for j, k in path)
        self.assertEqual(len(v.routes(rows)), 53)
        for bad in [rows[:-1], rows+rows[:1], [dict(rows[0], kind="40")]+rows[1:],
                    rows[:4]+[dict(rows[4], scene_name=v.event(4))]+rows[5:]]:
            with self.assertRaises(ValueError):
                v.routes(bad)

    def test_four_pages_require_explicit_count(self):
        raw = (struct.pack("<i", 8)+b"\x082DLayer\0\0\0\0"+struct.pack("<2I7i", 1, 2, -1, -1, 0, 0, 0, 256, 4)
               +bytes(8))
        for n in (None, 3, 5):
            with self.assertRaises(ValueError):
                v.proj.container(v.proj.nodes.Reader(raw, 0), 8, story_captions=n)
        self.assertEqual(v.proj.container(v.proj.nodes.Reader(raw, 0), 8, story_captions=4)[2], 4)

    def test_parent_end_is_inclusive(self):
        fields = [37, 81, 37, 66, 37, 66, -1]
        self.assertEqual(v.window(fields, [0, 1, 1], 100), (37, 82, True))
        for seq, flag, n in [([0]+fields[1:], 1, 100), (fields, 1, 81), (fields, 2, 100),
                             (fields[:-2]+[67, -1], 1, 100)]:
            with self.assertRaises(ValueError):
                v.window(seq, [0, flag, 0], n)

    def test_no_orphan_or_cross_event_page(self):
        k = dict(fields=[37, 81, 37, 66, 37, 66, -1], flags=[0, 1, 1], offset=42)
        child = ("hi", b"text", [], dict(scene_frame_count=30, scene_loop_frame=0), "x", 0, k, 0, 0)
        def continuation(prev):
            return v.page(child, 100, "a", {"sha256": "c"}, dict(display_text_lines="text", z2d_name="hi"),
                          None, {}, prev)
        p = dict(request="123", hold=False, event="a", local_end=37)
        self.assertEqual(continuation(p)["request"], "123")
        for prev in (None, dict(p, event="b"), dict(p, local_end=38), dict(p, hold=True)):
            with self.assertRaises(ValueError):
                continuation(prev)

    def test_nonzero_trigger_continuation_hold_and_drift(self):
        ch = dict(event="a", start_frame=50, end_frame_exclusive=150, frames=100)
        line = dict(event="a", request="x", host="ab", triggers=True, local_first=4, local_end=35, hold=False)
        second = dict(line, host="cd", triggers=False, local_first=36, local_end=67, hold=True)
        wave = dict(event="a", request="x", bus="VOICE", host="ab", sample=54*v.SPF,
                    end_sample=120*v.SPF+1, sha256="sha")
        v.captions([ch], [line, second], [wave])
        self.assertEqual([line["start_frame"], line["end_frame_exclusive"], second["start_frame"],
                          second["end_frame_exclusive"]], [54, 85, 86, 121])
        for bad in [dict(wave, sample=50*v.SPF), dict(wave, end_sample=151*v.SPF), dict(wave, host="cd")]:
            with self.assertRaises(ValueError):
                v.captions([ch], [line, second], [bad])

    def test_no_loss_of_eos(self):
        tail = dict(local_sample=0, samples_48000=102002)
        self.assertEqual(v.boundary(v.event(19), 30, [tail]), 34)
        self.assertEqual(v.boundary(v.event(15), 200, [dict(local_sample=1772*48, samples_48000=268925)]), 22)
        for event, length in [(3, 30), (2, 31)]:
            with self.assertRaises(ValueError):
                v.boundary(v.event(event), length, [tail])

    def test_suffix_exact_raw_alpha_screen_pcm_and_cue_guards(self):
        a = dict(event="a", audio=np.zeros((v.SPF*4, 2), "f"), yuv=np.zeros((4, 8), "B"), free=2)
        b = dict(a, event="b")
        def trim(x, keys="abcd", at=2):
            return v.suffix(x, b, keys, "xycd", at, 2)
        self.assertEqual(trim(a)["length"], 2)
        self.assertEqual(trim(a, "zzcd")["owner"], "b")
        samples, draw = a["audio"].copy(), a["yuv"].copy()
        samples[-1, 1] = .000001
        draw[2, 3] = 1
        for bad in [(dict(a, free=3),), (dict(a, audio=samples),), (dict(a, yuv=draw),),
                    (a, "abce"), (a, "abcd", 1)]:
            with self.assertRaises(ValueError):
                trim(*bad)

    def test_leaf_bus_and_delay_cannot_be_relabelled(self):
        row = dict(request_id="226", code_name="551", reqdata_count="1", reqdata_type="49",
                   marker_count="0", reqdata_ref_id_a="226", reqdata_ref_id_b="4294967295", smz_media="BGM",
                   fade_extra_hex="", ducking_extra_hex="")
        row.update({f"u32_{i:02}": str(vv) for i, vv in enumerate([49, 0, 1, 4500, 0, 1]+[16777472]*4)})
        v.verify_leaf(row, row, "226", "551", "BGM", 4500)
        for bus, delay in (("SE", 4500), ("BGM", 0), ("VOICE", 4500)):
            with self.assertRaises(ValueError):
                v.verify_leaf(row, row, "226", "551", bus, delay)
