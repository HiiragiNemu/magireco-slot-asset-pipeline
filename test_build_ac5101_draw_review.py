from pathlib import Path
import unittest

import numpy as np

from tools.frida_runtime_probe import build_ac5101_draw_review as film


class DrawReview(unittest.TestCase):
    def test_only_existing_loop_clocks(self):
        plans = {}
        for role, start, period in (("base", 0, 120), ("line", 13, 0), ("result", 85, 90),
                                    ("effect", 82, 60), ("flash", 30, 0)):
            plans[role] = [(role, i) if i < start else (role, start+(i-start) % period) if period else None
                           for i in range(360)]
        self.assertEqual(film.cycles(plans, 175), 185)
        for key in plans:
            bad = dict(plans, **{key: plans[key][:-1]+[("new", 1)]})
            with self.assertRaises(ValueError):
                film.cycles(bad, 175)
        with self.assertRaises(ValueError):
            film.cycles(plans, 174)

    def test_one_transform_before_strong_and_no_weak_in_rainbow(self):
        who = dict(event="t", entry="a", result_a="m", result_b="s")
        cards = {e: (None, None, dict(request=k)) for e, k in zip("awms", ["1513", "1527", "1528", "1529"])}
        g = dict(transformation="t", entry="a", results=["w", "m", "s"])
        self.assertEqual(film.arrangement(g, who, cards), list("awmts"))
        self.assertEqual(film.arrangement(dict(g, results=["m", "s"]), who, cards), list("amts"))
        for bad in (dict(entry="wrong"), dict(transformation="x"), dict(results=["w", "s", "m"]),
                    dict(results=["w", "w", "m", "s"])):
            with self.assertRaises(ValueError):
                film.arrangement(g | bad, who, cards)

    def test_attack_only_on_shared_effect_and_no_pcm_shift(self):
        x = np.random.default_rng(45).normal(0, .01, (1600, 2)).astype("<f4")
        original = x.copy()
        ref = film.scaled(x, .5, 0)
        np.testing.assert_array_equal(ref, original/2)
        for cut in (52, 53):
            actual = film.scaled(x, .5, cut)
            self.assertEqual(len(actual), 1600)
            np.testing.assert_array_equal(actual[191:], ref[191:])
            self.assertLess(float(np.max(abs(actual[0]))), .01*float(np.max(abs(ref[0]))))
        np.testing.assert_array_equal(original, x)
        for cut in (13, 51, 54):
            with self.assertRaises(ValueError):
                film.scaled(x, .5, cut)

    @staticmethod
    def series():
        routes, segments = [], []
        for i in range(10):
            entry, transform = f"e{i}", f"t{i}"
            seq = [("entry", entry), ("transformation", transform)]
            for k in range(i % 2, 3):
                result = f"r{i}-{k}"
                seq.append(("result", result))
                for mode in (["", transform] if k else [""]):
                    routes.append(dict(row=len(routes), entry=entry, transformation=mode, result=result))
            for role, name in seq:
                segments.append(dict(chapter=i+1, event=name, role=role, start_frame=len(segments)*100))
        return routes, segments

    def test_all_rows_and_cross_chapter_protection(self):
        routes, segments = self.series()
        mapped = film.references(routes, segments)
        self.assertEqual(len(mapped), 45)
        self.assertEqual(sum(x["transformation_frame"] != "" for x in mapped), 20)
        for bad in (dict(row=5), dict(result="r2-0"), dict(result=""), dict(result="e0")):
            with self.assertRaises(ValueError):
                film.references([routes[0] | bad]+routes[1:], segments)
        with self.assertRaises(ValueError):
            film.references(routes, segments[1:])

    def test_first_second_is_not_hidden_by_good_later_audio(self):
        x = np.random.default_rng(1513).normal(0, .05, (film.SPF*360, 2)).astype("<f4")
        self.assertEqual(len(film.first_effect(x, x)), 10)
        y = x.copy()
        y[:48000] = 0
        with self.assertRaises(ValueError):
            film.first_effect(x, y)

    def test_transform_zone_split(self):
        _, segments = self.series()
        people = []
        for i, s in enumerate(segments):
            s["start_frame"] = i*1000
            s["end_frame_exclusive"] = s["start_frame"]+700
            if s["role"] == "transformation":
                start = len(people)*700
                people.append(dict(event=s["event"], start_frame=start, end_frame_exclusive=start+700))
        opts, keys = film.encoder_plan(segments, people)
        self.assertEqual(opts[opts.index("-b:a")+1], "256k")
        self.assertEqual(len(keys), 46)
        self.assertIn(segments[24]["start_frame"]+279, keys)
        zones = opts[opts.index("-x264-params")+1].split("=", 1)[1].split("/")
        self.assertTrue(len(zones) > 6)
        for zone in zones:
            a, b, _ = zone.split(",")
            self.assertEqual(int(a)//1000, int(b)//1000)
            self.assertEqual(segments[int(a)//1000]["role"], "transformation")

    def queue(self):
        def item(i):
            return dict(group=i, family=f"f{i}", edition="zh", title=str(i), automatic_qa="PASSED",
                        human_status=film.old.HUMAN, publish_status=film.old.STOP, audio_profile="no_bgm",
                        frame_count=3000, review_file=str(i), sha256=str(i))
        queue = [item(i) for i in sorted(set(range(1, 40))-film.watch.HOLD)]
        queue[-2].update(family="ac5101", edition="none", frame_count=6934, sha256=film.OLD)
        queue[0]["frame_count"] += 90709-sum(x["frame_count"] for x in queue)
        held = [item(g) for g in film.watch.HOLD for _ in range(3)]
        families = [dict(family=x["family"], status="FIRST_WATCH", human_approved="False", publish="False",
                         path=x["review_file"], sha256=x["sha256"]) for x in queue]
        families[-2]["status"] = "FIRST_WATCH_TRANSFORMATIONS_ONLY"
        for name, names in (("QUARANTINED", film.QUARANTINE), ("HOLD", {x["family"] for x in held}),
                            ("AUDIENCE_CODE_AUDIT", range(54)), ("CLASSIFICATION_PENDING", range(54, 72))):
            families.extend(dict(family=str(k), status=name) for k in names)
        new = dict(sha256="new", path="draw.mp4", frame_rate="30/1", frame_count=film.N, edition="none",
                   audio_profile="no_bgm", automatic_qa="PASSED", human_status=film.old.HUMAN,
                   publish_status=film.old.STOP)
        return queue, held, [dict(old_sha256="retired")], families, new

    def test_one_replacement_not_an_extra_review_or_approval(self):
        queue, held, revisions, families, row = self.queue()
        result, updates, inventory, counts = film.replace(queue, held, revisions, families, row, Path("p"), "d")
        self.assertEqual(len(result), 29)
        self.assertEqual([x["group"] for x, y in zip(result, queue) if x != y], [38])
        self.assertEqual(result[-2]["review_file"], "draw.mp4")
        self.assertEqual(updates[-1]["old_sha256"], film.OLD)
        self.assertEqual(inventory[27]["human_approved"], "False")
        self.assertEqual(counts[film.SCOPE], 1)
        self.assertEqual(sum(counts.values()), 116)
        self.assertEqual(queue[-2]["sha256"], film.OLD)

    def test_block_held_duplicate_wrong_edition_and_quarantine(self):
        queue, held, revisions, families, row = self.queue()
        for bad in (dict(edition="ja"), dict(sha256=film.OLD), dict(sha256=held[0]["sha256"]),
                    dict(sha256=queue[0]["sha256"]), dict(sha256="retired"), dict(audio_profile="with_bgm"),
                    dict(human_status="APPROVED"), dict(publish_status="UPLOAD"), dict(frame_count=film.N-1)):
            with self.assertRaises(ValueError):
                film.replace(queue, held, revisions, families, row | bad, Path("p"), "d")
        for family in film.QUARANTINE:
            queue[0]["family"] = family
            with self.assertRaises(ValueError):
                film.replace(queue, held, revisions, families, row, Path("p"), "d")


if __name__ == "__main__":
    unittest.main()
