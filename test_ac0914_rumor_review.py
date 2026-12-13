from pathlib import Path
import unittest

from tools.frida_runtime_probe import build_ac0914_rumor_review as film


class RumorReview(unittest.TestCase):
    def setUp(self):
        self.plan = film.geo.pinned({}, film.TEXT, film.TEXT_SHA)
        self.records = []
        self.lines = []
        text = film.geo.keyed(self.plan["pages"], "key")
        for i, number in enumerate(film.base.ORDER):
            event = film.base.event(number)
            start, end = film.EDGES[i:i+2]
            self.records.append(dict(event=event, cut_sha256=event, start_frame=start, end_frame_exclusive=end))
            for j, key in enumerate(film.base.PAGE_KEYS[i]):
                self.lines.append(dict(text[key], event=event, cut_sha256=event, start_frame=start+10*j+1,
                                       local_first=10*j+1, end_frame_exclusive=start+10*j+10))

    def test_alias_is_a_page_not_an_extra_recording(self):
        cues, pages = film.windows(self.plan, self.records, self.lines)
        self.assertEqual([len(cues[k]) for k in ("ja", "zh")], [42, 42])
        table = {x["key"]: x for x in pages}
        self.assertEqual([x["event"] for x in pages if x["key"] == "003"], ["ac0914_002", "ac0914_019"])
        self.assertEqual(table["032"]["zh"], table["037_01"]["zh"])
        self.assertNotEqual(table["032"]["request"], table["037_01"]["request"])
        self.assertEqual(table["008"]["ja"].replace("\n", ""), table["008"]["text"])
        self.assertFalse(any(p["approved"] for p in pages))

    def test_page_binding_cannot_shift_or_drop(self):
        for bad in (dict(host_sha256="other"), dict(local_first=0), dict(cut_sha256="wrong"),
                    dict(request="8318"), dict(text="x"), dict(end_frame_exclusive=999)):
            with self.assertRaises(ValueError):
                film.windows(self.plan, self.records, [self.lines[0] | bad]+self.lines[1:])
        for lines in (self.lines[::-1], self.lines[1:], self.lines[:-1]):
            with self.assertRaises(ValueError):
                film.windows(self.plan, self.records, lines)

    def test_no_approved_translation_or_missing_line(self):
        for bad in (dict(status="APPROVED"), dict(scope="story"), dict(pages=self.plan["pages"][1:])):
            with self.assertRaises(ValueError):
                film.windows(self.plan | bad, self.records, self.lines)
        self.plan["pages"][5]["zh"] = ""
        with self.assertRaises(ValueError):
            film.windows(self.plan, self.records, self.lines)

    def test_chapter_order_and_seek(self):
        meta, chapters = film.chapter_index(self.records)
        self.assertIn(b"START=3984\nEND=4184", meta)
        self.assertEqual(chapters[3]["event"], "ac0914_019")
        keys = set(film.INTRA)
        obs = [dict(start=round(x["start_frame"]*1000/30), end=round(x["end_frame_exclusive"]*1000/30),
                    tags=dict(title=x["title"]), time_base="1/1000") for x in chapters]
        film.check_index(chapters, obs, keys)
        with self.assertRaises(ValueError):
            film.check_index(chapters, obs, keys-{3984})
        with self.assertRaises(ValueError):
            film.check_index(chapters, obs[:-1]+[dict(obs[-1], end=139401)], keys)
        with self.assertRaises(ValueError):
            film.chapter_index(self.records[:3]+self.records[4:])

    @staticmethod
    def group(n):
        return dict(group=n, family=str(n), edition="zh", automatic_qa="PASSED", human_status=film.HUMAN,
                    publish_status=film.STOP, frame_count=3000, review_file=str(n), sha256=str(n),
                    audio_profile="no_bgm", title=str(n))

    def test_only_one_added_to_first_watch(self):
        old = [self.group(g) for g in sorted(set(range(1, 40))-film.watch.HOLD)]
        old[0]["frame_count"] += 98262-3000*len(old)
        held = [self.group(g) for g in film.watch.HOLD for _ in range(3)]
        new = dict(self.group(40), edition="zh", frame_count=4184, path="new.mp4", frame_rate="30/1")

        def add(**kw):
            return film.append_group(old, held, [dict(old_sha256="superseded")], new | kw, Path("test"), "sha")

        result = add()
        self.assertEqual(result[:-1], old)
        self.assertEqual((result[-1]["family"], result[-1]["event_container_count"]), ("ac0914", 20))
        self.assertEqual(len(result), 30)
        for bad in (dict(sha256="superseded"), dict(sha256=held[0]["sha256"]), dict(edition="ja"),
                    dict(audio_profile="with_bgm"), dict(human_status="approved"), dict(sha256=old[0]["sha256"])):
            with self.assertRaises(ValueError):
                add(**bad)

    def test_one_family_added_preserving_other_partial_status(self):
        family_states = ["FIRST_WATCH"]*28+["FIRST_WATCH_CARD_COMPOSITE_REVIEW"]+["HOLD"]*10
        family_states += ["AUDIENCE_CODE_AUDIT"]*53+["CLASSIFICATION_PENDING"]*18+["QUARANTINED"]*5
        families = [dict(family=str(i), status=s, path=str(i) if i < 29 else "", sha256=str(i) if i < 29 else "",
                         human_approved="False", publish="False") for i, s in enumerate(family_states)]
        families.append(dict(families[-1], family="ac0914", status="AUDIENCE_CODE_AUDIT"))
        rows = [self.group(i) for i in range(29)]+[dict(self.group(40), family="ac0914")]
        held = [self.group(i) for i in range(29, 39)]
        items, states = film.inventory(families, rows, held)
        self.assertEqual(items[:-1], families[:-1])
        self.assertEqual(sum(states.values()), 116)
        self.assertEqual(items[-1]["status"], "FIRST_WATCH_FOREGROUND_REVIEW")
        self.assertEqual(items[-1]["human_approved"], "False")
        families[-1]["status"] = "QUARANTINED"
        with self.assertRaises(ValueError):
            film.inventory(families, rows, held)
