import unittest
from pathlib import Path

from tools.frida_runtime_probe import build_ac5004_chance_showcase as film


class ChanceCollection(unittest.TestCase):
    def setUp(self):
        frames = [0, 150, 300, 450, 600, 811]
        self.chapters = [dict(event=str(t), start_frame=t, cut_end=t+150) for t in frames]
        self.tracks = [dict(event=str(t), bus="VOICE", request="2845", sound_id=15603, local_sample=32000,
                            destination_sample=(t+20)*1600) for t in frames]

    def test_caption_offsets_follow_wrapped_tail(self):
        cues, pages = film.windows(self.chapters, self.tracks)
        self.assertEqual([x["start_frame"] for x in pages], [20, 170, 320, 470, 620, 831])
        self.assertFalse(any(x["approved"] for x in pages))
        for lang in ("ja", "zh"):
            self.assertEqual([film.grid.alpha.first_visible(x["end_ms"]) for x in cues[lang]],
                             [50, 200, 350, 500, 650, 861])

    def test_child_only_or_partial_call(self):
        for bad in (dict(destination_sample=0), dict(local_sample=0), dict(sound_id=9032), dict(bus="SE")):
            with self.assertRaises(ValueError):
                film.windows(self.chapters, [dict(self.tracks[0], **bad), *self.tracks[1:]])
        with self.assertRaises(ValueError):
            film.windows(self.chapters, self.tracks+self.tracks[:1])

    @staticmethod
    def group(n):
        return dict(group=n, family=str(n), edition="zh", automatic_qa="PASSED", human_status=film.HUMAN,
                    publish_status=film.STOP, frame_count=3000, review_file=str(n), sha256=str(n),
                    audio_profile="no_bgm", title=str(n))

    def test_only_one_added_to_first_watch(self):
        old = [self.group(g) for g in sorted(set(range(1, 37))-film.watch.HOLD)]
        old[0]["frame_count"] += 78676-3000*len(old)
        held = [self.group(g) for g in film.watch.HOLD for _ in range(3)]
        new = dict(self.group(37), frame_count=1087, path="new.mp4", frame_rate="30/1")

        def add(**kw):
            return film.append_group(old, held, [dict(old_sha256="superseded")], new | kw, Path("test"), "sha")

        result = add()
        self.assertEqual(result[:-1], old)
        self.assertEqual((result[-1]["family"], result[-1]["event_container_count"]), ("ac5004", 7))
        self.assertEqual(len(result), 27)
        for bad in (dict(sha256="superseded"), dict(sha256=held[0]["sha256"]), dict(edition="none"),
                    dict(audio_profile="with_bgm"), dict(human_status="approved"), dict(sha256=old[0]["sha256"])):
            with self.assertRaises(ValueError):
                add(**bad)

    def test_one_promotion_no_approval(self):
        families = [dict(family=str(i), status=s, path=str(i) if i < 26 else "", sha256=str(i) if i < 26 else "",
                         human_approved="False", publish="False") for i, s in enumerate(
                ["FIRST_WATCH"]*26+["HOLD"]*10+["AUDIENCE_CODE_AUDIT"]*55+
                ["QUARANTINED"]*5+["CLASSIFICATION_PENDING"]*19)]
        families.append(dict(families[36], family="ac5004"))
        rows = [self.group(i) for i in range(26)]+[dict(self.group(37), family="ac5004")]
        held = [self.group(i) for i in range(26, 36)]
        items, states = film.inventory(families, rows, held)
        self.assertEqual(items[:-1], families[:-1])
        self.assertEqual(sum(states.values()), 116)
        self.assertEqual(items[-1]["human_approved"], "False")
        families[-1]["status"] = "QUARANTINED"
        with self.assertRaises(ValueError):
            film.inventory(families, rows, held)
