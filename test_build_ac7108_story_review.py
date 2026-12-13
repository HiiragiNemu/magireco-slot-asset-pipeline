import json
from pathlib import Path
import unittest

from tools.frida_runtime_probe import build_ac7108_story_review as film


class StoryNine(unittest.TestCase):
    def setUp(self):
        self.records = [dict(event=e, cut_sha256=str(i), start_frame=a, end_frame_exclusive=b)
                        for i, (e, a, b) in enumerate(zip(film.base.EVENTS, (0, 2009, 3982), (2009, 3982, 4012)))]
        self.plan = json.loads(film.TEXT.read_text(encoding="utf-8"))
        self.names = json.loads((film.TOOL/"speaker_display_registry_v1.json").read_text(encoding="utf-8"))["speakers"]
        self.tracks = []
        for i, page in enumerate(self.plan["pages"]):
            chapter = self.records[int(i >= 6)]
            if i in (0, 6):
                self.tracks.append(dict(bus="SE", request="10281" if i == 0 else "10282"))
            t = (1, 75, 162, 222, 301, 382, 89, 178, 290, 392)[i]
            a = chapter["start_frame"]+t
            b = (44, 116, 218, 273, 376, 427, 2182, 2248, 2365, 2459)[i]
            self.tracks.append(dict(page, bus="VOICE", cut_sha256=chapter["cut_sha256"], event=chapter["event"],
                                    frame=a, local_frame=t, sample=a*1600, caption_first=a, caption_end=b,
                                    host_sha256="host"))

    def lines(self, tracks):
        return film.windows(self.plan, self.names, self.records, tracks)

    def test_parent_keys_survive_ms_roundtrip(self):
        self.assertEqual(film.file_sha256(film.TEXT), film.TEXT_SHA)
        cues, pages = self.lines(self.tracks)
        self.assertEqual([x["request"] for x in pages], list(film.REQUESTS))
        for lang in ("ja", "zh"):
            for cue, page in zip(cues[lang], pages, strict=True):
                self.assertEqual(film.grid.alpha.first_visible(cue["start_ms"]), page["start_frame"])
                self.assertEqual(film.grid.alpha.first_visible(cue["end_ms"]), page["end_frame_exclusive"])
                self.assertFalse(page["approved"])
        self.assertEqual(cues["zh"][-1]["text"], "七海八千代：鹤……乃……")
        self.assertEqual(cues["ja"][2]["text"], "美樹さやか：ほむら！？ほむら！？")
        self.assertEqual(pages[6]["start_frame"], 2098)

    def test_no_child_local_fallback_or_changed_binding(self):
        for bad in (dict(local_frame=0), dict(frame=89, caption_first=89, sample=89*1600),
                    dict(caption_end=2500), dict(sample=3356801), dict(speaker="kuro"), dict(text=""),
                    dict(sha256="different"), dict(cut_sha256="0")):
            with self.subTest(change=bad), self.assertRaises(ValueError):
                self.lines(self.tracks[:8]+[self.tracks[8] | bad]+self.tracks[9:])

    def test_only_expected_requests(self):
        for bad in (self.tracks[1:], self.tracks[:-1], self.tracks+self.tracks[:1], self.tracks[::-1],
                    [dict(bus="BGM", request="10281")]+self.tracks[1:]):
            with self.assertRaises(ValueError):
                self.lines(bad)

    def test_cues_are_review_only(self):
        self.plan["status"] = "APPROVED"
        with self.assertRaises(ValueError):
            self.lines(self.tracks)

    def test_bookmarks_preserve_last_second(self):
        meta, chapters = film.chapter_index(self.records)
        self.assertIn(b"START=3982\nEND=4012", meta)
        keyframes = {x["start_frame"] for x in chapters}
        obs = [dict(start=round(x["start_frame"]*1000/30), end=round(x["end_frame_exclusive"]*1000/30),
                    tags=dict(title=x["title"]), time_base="1/1000") for x in chapters]
        film.check_index(chapters, obs, keyframes)
        with self.assertRaises(ValueError):
            film.check_index(chapters, obs, keyframes-{3982})
        with self.assertRaises(ValueError):
            film.check_index(chapters, obs[:-1]+[dict(obs[-1], end=133700)], keyframes)
        with self.assertRaises(ValueError):
            film.chapter_index(self.records[:2])

    @staticmethod
    def group(n):
        return dict(group=n, family=str(n), edition="zh", automatic_qa="PASSED", human_status=film.HUMAN,
                    publish_status=film.STOP, frame_count=3000, review_file=str(n), sha256=str(n),
                    audio_profile="no_bgm", title=str(n))

    def test_only_one_added_to_first_watch(self):
        old = [self.group(g) for g in sorted(set(range(1, 39))-film.watch.HOLD)]
        old[0]["frame_count"] += 86697-3000*len(old)
        held = [self.group(g) for g in film.watch.HOLD for _ in range(3)]
        new = dict(self.group(39), edition="zh", frame_count=4012, path="new.mp4", frame_rate="30/1")

        def add(**kw):
            return film.append_group(old, held, [dict(old_sha256="superseded")], new | kw, Path("test"), "sha")

        result = add()
        self.assertEqual(result[:-1], old)
        self.assertEqual((result[-1]["family"], result[-1]["event_container_count"]), ("ac7109", 3))
        self.assertEqual(len(result), 29)
        for bad in (dict(sha256="superseded"), dict(sha256=held[0]["sha256"]), dict(edition="ja"),
                    dict(audio_profile="with_bgm"), dict(human_status="approved"), dict(sha256=old[0]["sha256"])):
            with self.assertRaises(ValueError):
                add(**bad)

    def test_one_family_added_preserving_other_partial_status(self):
        family_states = ["FIRST_WATCH"]*27+["FIRST_WATCH_TRANSFORMATIONS_ONLY"]+["HOLD"]*10
        family_states += ["AUDIENCE_CODE_AUDIT"]*54+["CLASSIFICATION_PENDING"]*18+["QUARANTINED"]*5
        families = [dict(family=str(i), status=s, path=str(i) if i < 28 else "", sha256=str(i) if i < 28 else "",
                         human_approved="False", publish="False") for i, s in enumerate(family_states)]
        families.append(dict(families[-1], family="ac7109", status="AUDIENCE_CODE_AUDIT"))
        rows = [self.group(i) for i in range(28)]+[dict(self.group(39), family="ac7109")]
        held = [self.group(i) for i in range(28, 38)]
        items, states = film.inventory(families, rows, held)
        self.assertEqual(items[:-1], families[:-1])
        self.assertEqual(sum(states.values()), 116)
        self.assertEqual(items[-1]["status"], "FIRST_WATCH")
        self.assertEqual(items[-1]["human_approved"], "False")
        families[-1]["status"] = "QUARANTINED"
        with self.assertRaises(ValueError):
            film.inventory(families, rows, held)
