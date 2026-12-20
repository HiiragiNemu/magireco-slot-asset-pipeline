import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import build_ac0912_guide_edit as e
from tools.frida_runtime_probe import build_ac0912_guide_review as r


def host(a, n, mode=3):
    b = a+n-1
    return dict(fields=json.dumps([a, b]*3+[-1]), flags=json.dumps([0, mode, 1]))


def panels():
    rows = []
    for size in "SL":
        for num in range(1, 23):
            panel = f"{size}_{num:02d}_test"
            choice = e.CHOICES.get(panel[2:4], "chance")
            rows.append(dict(panel=panel, entry=panel+"-a", wheel=panel+"-b",
                             result=panel+"-c", title=size+"_"+choice))
    return rows


class GuideEditTests(unittest.TestCase):
    def test_selection_is_an_actual_pair(self):
        rows = panels()
        grouped, choices, titles = e.partition(rows+rows)
        self.assertEqual((44, 14, 14), (len(grouped), len(choices), len(titles)))
        self.assertEqual(titles["S_cz"], rows[1])
        self.assertNotEqual(titles["S_win"]["result"], titles["L_win"]["result"])
        for bad in (rows[1:], rows[::-1], [rows[0], dict(rows[1], title="S_haz")]+rows[2:],
                    rows+[dict(rows[0], wheel="else")], rows+[dict(rows[1], result="unbound")]):
            with self.assertRaises(ValueError):
                e.partition(bad)

    def test_actor_intro_is_never_looped(self):
        seq = e.actor_clock(host(15, 158))
        self.assertEqual([seq[x-15] for x in (15, 93, 94, 172, 173, 199, 200, 251, 252, 254)],
                         [0, 78, 79, 157, 79, 105, 106, 157, 79, 81])
        with self.assertRaises(ValueError):
            e.actor_clock(host(0, 158))

    def test_distinguish_phase_from_effect(self):
        for n, carry, trim in [(96, 8, 73), (144, 56, 25)]:
            values = e.wheel_clock(host(0, 2*n), n, 215)
            self.assertEqual([values[x] % n for x in [0, e.WHEEL, 200]], [0, trim, carry])
            self.assertTrue(all(x >= n for x in values[e.WHEEL:]))
            self.assertEqual(set(values[12:e.WHEEL] % n), set(range(n)))
        with self.assertRaises(ValueError):
            e.wheel_clock(host(0, 192, 1), 96, 215)

    def test_additive_uses_actual_mask_without_overflow(self):
        bg = np.array([[[10, 127, 200], [29, 64, 4]]], dtype=np.uint8)
        src = np.full_like(bg, 255)
        mask = np.array([[255, 0]], dtype=np.uint8)
        out = e.add(bg, src, mask)
        np.testing.assert_array_equal(out, [[[214, 255, 255], [29, 64, 4]]])
        np.testing.assert_array_equal(e.add(bg, src), src)
        with self.assertRaises(ValueError):
            e.add(bg, src, mask[:, :1])

    def test_real_end_of_each_sound_not_fixed_parent_duration(self):
        self.assertEqual(e.frames_for(270129), 169)
        self.assertEqual(e.frames_for(16800+354001), 232)
        self.assertEqual(e.frames_for(80000+59029), 87)
        self.assertEqual(e.frames_for(1600), 1)
        self.assertEqual(e.frames_for(1601), 2)

    def test_bus_not_asset_name(self):
        x = dict(bus="SE", request="424", action="INCLUDE")
        self.assertTrue(e.active(x))
        for k in ("226", "227", "228"):
            self.assertFalse(e.active(dict(x, bus="BGM", request=k, action="EXCLUDE_BGM")))
            with self.assertRaises(ValueError):
                e.active(dict(x, request=k))
        for bad in [dict(bus="BGM"), dict(bus="UNKNOWN"), dict(request="8244")]:
            with self.assertRaises(ValueError):
                e.active(dict(x, **bad))

    def test_sound_alias_requires_same_phase(self):
        x = dict(bus="SE", parent="803", request="424", sound_id="a", start_sample="46608",
                 samples="12000", sha256="abc", clock="event_ms", host="", code="code")
        self.assertEqual(e.sound_key([x]), e.sound_key([dict(x, event="other")]))
        for field in ("start_sample", "sha256", "host", "bus", "request", "parent"):
            self.assertNotEqual(e.sound_key([x]), e.sound_key([{**x, field: "changed"}]))

    def test_caption_clock_and_source_gates(self):
        x = dict(event="a", bus="VOICE", request="8244", code="x_モキュモッキュ",
                 sample=80000, stop=161027, clock="parent_frame")
        chapters = [dict(start_frame=0, end_frame_exclusive=200)]
        for bad in (dict(clock="child_local"), dict(sample=80001), dict(code="x_キュ")):
            with self.assertRaisesRegex(ValueError, "non-parent"):
                e.subtitles([dict(x, **bad)], chapters)
        with self.assertRaisesRegex(ValueError, "overlapping"):
            e.subtitles([x, x], chapters)


class GuideReviewTests(unittest.TestCase):
    def test_guide_label_does_not_retime_or_rewrite_chinese(self):
        tracks = [dict(bus="SE")]
        cues = {"ja": [], "zh": []}
        for i in range(66):
            req, code = ("8243", "26443_sqb_小キュ切替_キュ") if i < 44 else ("8227", "26427_sqb_小さいキュゥべえ_ッキュ")
            frame = i*40
            tracks.append(dict(bus="VOICE", request=req, code=code, sample=frame*e.SPF, clock="parent_frame"))
            ms = frame*1000//30
            for lang, text in zip(cues, (code.split("_")[-1]+"！", "小丘比：啾！")):
                cues[lang].append(dict(start_ms=ms, end_ms=ms+1000, text=text))
        out = r.caption_revision(cues, tracks[::-1])
        self.assertEqual(out["zh"], cues["zh"])
        self.assertEqual(cues["ja"][0]["text"], "キュ！")
        self.assertEqual(out["ja"], [dict(x, text="小さいキュゥべえ："+x["text"]) for x in cues["ja"]])
        for change in (dict(sample=1), dict(sample=e.SPF), dict(clock="child_local"),
                       dict(code="26443_other_小キュ切替_キュ"), dict(request="8227")):
            with self.assertRaises(ValueError):
                r.caption_revision(cues, [dict(tracks[1], **change)]+tracks[2:])
        with self.assertRaisesRegex(ValueError, "missing speaker"):
            r.caption_revision(cues, tracks[:45])
        cues["zh"][2]["end_ms"] += 1
        with self.assertRaises(ValueError):
            r.caption_revision(cues, tracks)

    def test_only_exact_none_can_be_reused(self):
        with TemporaryDirectory() as tmp, patch.object(r, "NONE_R2", e.sha(b"good")):
            root = Path(tmp).resolve()
            old, new = root/(r.OUT+".staging-r2"), root/"new"
            old.mkdir()
            new.mkdir()
            r.reuse_none(root, new)
            self.assertEqual(list(new.iterdir()), [])
            src = old/r.FILES["none"]
            src.write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "different r2 trial"):
                r.reuse_none(root, new)
            src.write_bytes(b"good")
            (old/r.FILES["ja"]).write_bytes(b"old caption")
            r.reuse_none(root, new)
            self.assertTrue((new/src.name).samefile(src))
            self.assertEqual(list(new.iterdir()), [new/src.name])

    def test_isolated_clock_from_actual_decode(self):
        rand = np.random.default_rng(417)
        wave = rand.normal(size=(5200, 2)).astype(np.float32)
        other = rand.normal(size=(6400, 2)).astype(np.float32)
        pcm = other.copy()
        pcm[0:5200] += wave
        self.assertEqual(r.lag(pcm, pcm, wave, 0), 1.0)
        delayed = other.copy()
        delayed[1:5201] += wave
        with self.assertRaisesRegex(ValueError, "misplaced cue"):
            r.lag(delayed, pcm, wave, 0)

    def test_reference_preserves_global_subtitle_time(self):
        film = np.zeros((16, 2), dtype=np.uint8)
        self.assertEqual(r.ref_chunk(film, 9, 13, None, None).shape, (4, 2))
        with patch.object(r.story.rocket, "render") as render:
            r.ref_chunk(film, 9, 13, "setpts=N*1000+1,setpts=N", None)
            self.assertEqual(render.call_args[0][1], "setpts=(N+9)*1000+1,setpts=N")
        with self.assertRaises(ValueError):
            r.ref_chunk(film, 9, 13, "setpts=N", None)

    def test_immutable_readback(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp).resolve()
            blob = {"SHA256SUMS.txt": b"digest", "x": b"yes"}
            for k, v in blob.items():
                (d/k).write_bytes(v)
            hashes = {"x": e.sha(b"yes")}
            r.readback(d, blob, hashes)
            (d/"x").write_bytes(b"no")
            with self.assertRaises(ValueError):
                r.readback(d, blob, hashes)

    def test_no_auto_promotion(self):
        media = [dict(family=r.FAMILY, edition=k, sha256=k, frame_count=e.N, path=r.FILES[k],
                      audio_profile="no_bgm", human_status=r.HUMAN, automatic_qa="PASSED",
                      publish_status=r.STOP) for k in r.FILES]
        for delta in (dict(human_status="APPROVED"), dict(frame_count=200), dict(edition="ja"),
                      dict(family="ac6004"), dict(audio_profile="with_bgm"), dict(sha256="ja")):
            with self.assertRaisesRegex(ValueError, "new group drift|nonunique"):
                r.extend([], [], [], [], [dict(media[0], **delta)]+media[1:], "proof", "digest")
