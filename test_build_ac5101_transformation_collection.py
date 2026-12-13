import unittest
from pathlib import Path

import numpy as np

from tools.frida_runtime_probe import build_ac5101_transformation_collection as film


class TransformationCollection(unittest.TestCase):
    def setUp(self):
        self.registry = film.geo.pinned({}, film.base.six.TOOL/"speaker_display_registry_v1.json",
                                        film.REGISTRY)["speakers"]
        self.rows = []
        pos = 0
        for i, (who, frames, extra) in enumerate(zip(
                ["いろは", "まどか", "やちよ", "さやか", "鶴乃", "杏子", "さな", "ﾏﾐ", "ﾌｪﾘｼｱ", "ほむら"],
                [544, 871, 554, 981, 458, 806, 403, 830, 428, 866],
                [0, 0, 120, 0, 0, 21, 52, 0, 0, 0], strict=True)):
            period = 90 if i == 3 else 30
            self.rows.append(dict(event=f"ac5101_{i:03}", label=f"変身確定;{who}変身_{i:03}", start_frame=pos,
                                  cut_frames=frames, end_frame_exclusive=pos+frames+extra, editorial_tail=extra,
                                  loop=frames-period, period=period, overrun=extra*1600, request=str(1517+i)))
            pos += frames+extra

    def test_names_use_role_registry_and_actual_chapter_starts(self):
        data, rows = film.index(self.rows, self.registry)
        self.assertEqual(data.count(b"[CHAPTER]"), 10)
        self.assertEqual(rows[6]["title"], "07 二叶莎奈")
        self.assertEqual(rows[7]["title"], "08 巴麻美")
        self.assertEqual(rows[8]["title"], "09 深月菲莉希亚")
        self.assertEqual([x["start_frame"] for x in rows], [0,544,1415,2089,3070,3528,4355,4810,5640,6068])
        self.assertEqual(rows[-1]["end_frame_exclusive"], 6934)

    def test_incomplete_and_reordered_chapters_fail(self):
        for rows in [self.rows[:-1], self.rows[::-1], self.rows[:-1]+[self.rows[0]]]:
            with self.assertRaises(ValueError):
                film.index(rows, self.registry)
        for diff in (dict(overrun=0), dict(start_frame=1416), dict(label="変身確定;杏子変身_002")):
            with self.assertRaises(ValueError):
                film.index(self.rows[:2]+[self.rows[2] | diff]+self.rows[3:], self.registry)

    def test_seek_and_titles_checked_not_just_chapter_count(self):
        _, rows = film.index(self.rows, self.registry)
        pos = {x["start_frame"] for x in rows}
        obs = [dict(start=round(x["start_frame"]*1000/30), end=round(x["end_frame_exclusive"]*1000/30),
                    tags=dict(title=x["title"]), time_base="1/1000") for x in rows]
        film.check_index(rows, obs, pos)
        with self.assertRaises(ValueError):
            film.check_index(rows, obs, pos-{544})
        for diff in (dict(tags=dict(title="错误")), dict(start=1)):
            with self.assertRaises(ValueError):
                film.check_index(rows, [obs[0] | diff]+obs[1:], pos)

    def test_quiet_effect_missing_or_shifted_even_when_loud_prefix_survives(self):
        raw = np.random.default_rng(123).normal(0, 1e-6, (4096, 2)).astype("<f4")
        self.assertAlmostEqual(film.tail_similarity(raw, raw)["similarity"], 1)
        for bad in (raw*0, raw*.3, np.roll(raw, 1, 0), raw[:1500]):
            with self.assertRaises(ValueError):
                film.tail_similarity(raw, bad)

    @staticmethod
    def group(n):
        return dict(group=n, family=str(n), edition="zh", automatic_qa="PASSED", human_status=film.HUMAN,
                    publish_status=film.STOP, frame_count=3000, review_file=str(n), sha256=str(n),
                    audio_profile="no_bgm", title=str(n))

    def test_only_one_added_to_first_watch(self):
        old = [self.group(g) for g in sorted(set(range(1, 38))-film.watch.HOLD)]
        old[0]["frame_count"] += 79763-3000*len(old)
        held = [self.group(g) for g in film.watch.HOLD for _ in range(3)]
        new = dict(self.group(38), edition="none", frame_count=6934, path="new.mp4", frame_rate="30/1")

        def add(**kw):
            return film.append_group(old, held, [dict(old_sha256="superseded")], new | kw, Path("test"), "sha")

        result = add()
        self.assertEqual(result[:-1], old)
        self.assertEqual((result[-1]["family"], result[-1]["event_container_count"]), ("ac5101", 10))
        self.assertEqual(len(result), 28)
        for bad in (dict(sha256="superseded"), dict(sha256=held[0]["sha256"]), dict(edition="ja"),
                    dict(audio_profile="with_bgm"), dict(human_status="approved"), dict(sha256=old[0]["sha256"])):
            with self.assertRaises(ValueError):
                add(**bad)

    def test_one_promotion_no_approval(self):
        families = [dict(family=str(i), status=s, path=str(i) if i < 27 else "", sha256=str(i) if i < 27 else "",
                         human_approved="False", publish="False") for i, s in enumerate(
                ["FIRST_WATCH"]*27+["HOLD"]*10+["AUDIENCE_CODE_AUDIT"]*55+
                ["QUARANTINED"]*5+["CLASSIFICATION_PENDING"]*18)]
        families.append(dict(families[-1], family="ac5101"))
        rows = [self.group(i) for i in range(27)]+[dict(self.group(38), family="ac5101")]
        held = [self.group(i) for i in range(27, 37)]
        items, states = film.inventory(families, rows, held)
        self.assertEqual(items[:-1], families[:-1])
        self.assertEqual(sum(states.values()), 116)
        self.assertEqual(items[-1]["status"], "FIRST_WATCH_TRANSFORMATIONS_ONLY")
        self.assertEqual(items[-1]["human_approved"], "False")
        families[-1]["status"] = "QUARANTINED"
        with self.assertRaises(ValueError):
            film.inventory(families, rows, held)
