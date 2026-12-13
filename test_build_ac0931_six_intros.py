import unittest
from pathlib import Path

from tools.frida_runtime_probe import build_ac0931_six_intros as film


class UwasaReview(unittest.TestCase):
    def setUp(self):
        self.plan = film.geo.pinned({}, film.TEXT, film.TEXT_SHA)
        self.curated = film.geo.pinned({}, film.ACCEPTED, film.JP_SHA)["accepted"]
        self.clips, self.tracks = [], []
        for i, req in enumerate(film.REQUESTS):
            self.clips.append(dict(event=str(i), first=i*630, end=(i+1)*630, request=req))
            self.tracks.append(dict(event=str(i), local_frame=1, global_frame=i*630+1,
                                    request=req, bus="VOICE", sha256="recording"))

    def build(self):
        return film.windows(self.plan, self.curated, self.clips, self.tracks)

    def test_recording_clock_plus_parent_frame_quantized_once(self):
        cues, pages = self.build()
        self.assertEqual(len(pages), 35)
        self.assertEqual([p["start_frame"] for p in pages if p["request"] == "8354"][0], 1890+1+32)
        self.assertEqual({x["request"] for x in pages if x["listening_draft"]}, {"8358", "8354"})
        self.assertEqual(sum(x["prior"] is not None for x in pages), 22)
        for lang in ("zh", "ja"):
            for page, cue in zip(pages, cues[lang], strict=True):
                self.assertFalse(page["approved"])
                self.assertEqual(page["start_frame"], film.grid.alpha.first_visible(cue["start_ms"]))
                self.assertEqual(page["end_frame_exclusive"], film.grid.alpha.first_visible(cue["end_ms"]))

    def test_missing_fourth_or_local_without_parent(self):
        self.tracks[3]["global_frame"] = 1
        with self.assertRaises(ValueError):
            self.build()
        del self.clips[3]
        with self.assertRaises(ValueError):
            self.build()

    def test_no_promotion_or_early_subtitle(self):
        self.plan["status"] = "APPROVED"
        with self.assertRaises(ValueError):
            self.build()
        self.plan["status"] = "DRAFT_NOT_OWNER_APPROVED"
        self.plan["pages"]["8354"][1][0] = 100
        with self.assertRaises(ValueError):
            self.build()

    def test_preserve_curated_dialogue_and_address(self):
        self.plan["pages"]["8356"][5][3] = "环小姐"
        with self.assertRaises(ValueError):
            self.build()
        self.plan["pages"]["8356"][5][3] = "环同学"
        self.plan["pages"]["8357"][0][2] = "異なる台詞"
        with self.assertRaises(ValueError):
            self.build()

    @staticmethod
    def item(g):
        return dict(group=g, family="ac7206" if g == 7 else str(g), edition="zh", automatic_qa="PASSED",
                    human_status=film.HUMAN, publish_status=film.STOP, frame_count=3000,
                    review_file=str(g), sha256=str(g), audio_profile="no_bgm", title=str(g))

    def test_append_one_playable_item_not_three_and_suppress_duplicates(self):
        old = [self.item(g) for g in sorted(set(range(1, 36))-film.watch.HOLD)]
        old[0]["frame_count"] += 74896-3000*len(old)
        held = [self.item(g) for g in film.watch.HOLD for _ in range(3)]
        new = dict(self.item(36), frame_count=3780, path="new.mp4", frame_rate="30/1")

        def append(**updates):
            return film.append_group(old, held, [], new | updates, Path("evidence"), "digest")

        rows = append()
        self.assertEqual(len(rows), 26)
        self.assertEqual(rows[-1]["family"], "ac0931")
        self.assertEqual(rows[-1]["content_type"], "gameplay_effect")
        self.assertEqual([x["review_file"] for x in rows[:-1]], [x["review_file"] for x in old])
        self.assertEqual([x["group"] for x, y in zip(rows, old) if x != y], [7])
        for bad in (dict(sha256=old[0]["sha256"]), dict(sha256=held[0]["sha256"]),
                    dict(edition="ja"), dict(human_status="APPROVED"), dict(audio_profile="with_bgm")):
            with self.assertRaises(ValueError):
                append(**bad)

    def test_scope_preserves_holds_and_quarantine(self):
        families = [dict(family=str(i), state=s) for i, s in enumerate(
            [film.HUMAN]*35+["AUDIENCE_CODE_AUDIT"]*56+["QUARANTINED"]*5+["CLASSIFICATION_PENDING"]*19)]
        families.append(dict(family="ac0931", state="AUDIENCE_CODE_AUDIT"))
        rows = [dict(family=str(i), review_file="movie", sha256=str(i)) for i in range(25)]
        rows.append(dict(rows[0], family="ac0931", sha256="new"))
        held = [dict(family=str(i)) for i in range(25, 35)]
        items, counts = film.inventory(families, rows, held)
        self.assertEqual(sum(counts.values()), 116)
        self.assertEqual(sum(bool(x["path"]) for x in items), 26)
        self.assertFalse(any(x["publish"] for x in items))
        families[-1]["state"] = "QUARANTINED"
        with self.assertRaises(ValueError):
            film.inventory(families, rows, held)
