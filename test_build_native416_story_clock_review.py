import unittest

import numpy as np

from tools.frida_runtime_probe import build_native416_story_clock_review as b


def page(req, host, a, z, ja, zh):
    return dict(event="ac7105_002", host=host, request=req, first=a, end=z, base=1840,
                parent_sha256="A"*64, ja=ja, zh=zh)


class Review(unittest.TestCase):
    def test_sana(self):
        voice = page("8695", "san", 366, 447, "二葉さな：っ…アイちゃん！", "二叶莎奈：……小爱！")
        following = page("", "san_01", 414, 450, "アイちゃん！", "小爱！")
        pages, subs = b.captions([voice, following])
        self.assertEqual(pages[0]["end_frame_exclusive"], 2254)
        self.assertEqual(subs["ja"][0]["end_ms"], subs["ja"][1]["start_ms"])
        self.assertEqual(subs["zh"][0]["text"]+subs["zh"][1]["text"], voice["zh"])
        self.assertEqual(voice["end"], 447)
        for change in (dict(first=413), dict(host="other"), dict(request="1"), dict(event="ac7104_001")):
            with self.assertRaises(ValueError):
                b.captions([voice, dict(following, **change)])

    def test_fer(self):
        a = page("8548", "fer", 199, 229, "深月フェリシア：ぷはっ！なんだこ", "深月菲莉希亚：噗哈！这是什么——")
        z = page("", "fer_01", 228, 276, "なんだこりゃうめー！", "这也太好喝了吧！")
        p, _ = b.captions([a, z])
        self.assertEqual(p[0]["end_frame_exclusive"], p[1]["start_frame"])
        self.assertEqual((p[0]["ja"]+p[1]["ja"]).count("なんだこ"), 1)

    def test_ordinary_overlap_rejected(self):
        a = page("1", "story", 1, 32, "うい", "忧")
        with self.assertRaises(ValueError):
            b.captions([a, dict(a, first=31, end=40)])

    def test_exact_grid_after_join(self):
        for t in range(10):
            a = page("1", "story", t, t+31, "うい", "忧")
            p, cues = b.captions([a])
            for lang in cues:
                for field, key in (("start_ms", "start_frame"), ("end_ms", "end_frame_exclusive")):
                    self.assertEqual(b.grid.alpha.first_visible(cues[lang][0][field]), p[0][key])

    def test_names(self):
        sana = page("8691", "ai", 8, 28, "さナ", "纱奈。")
        kuroe = page("9008", "k", 350, 386, "黒江：環さん！？", "黑江：环同学！？")
        pages, _ = b.captions([sana, kuroe])
        self.assertEqual(pages[0]["zh"], "莎奈。")
        self.assertEqual(pages[1]["zh"], kuroe["zh"])
        with self.assertRaises(ValueError):
            b.captions([dict(kuroe, zh="黑：环小姐！？")])

    def test_wrap(self):
        self.assertEqual(b.wrap("上\n中\n下", "abc", "zh"), "上\n中下")
        self.assertEqual(b.wrap("七海八千代：Magius的据点在哪里？", "cap7107_story7_yac_002", "zh"),
                         "七海八千代：\nMagius的据点在哪里？")
        with self.assertRaises(ValueError):
            b.wrap("あ"*19, "cap7101_story1", "ja")

    def test_frames_lost_across_chunks(self):
        x = np.zeros((481, 416*232*3//2), np.uint8)
        y = x.copy()
        x[-1] = 47
        with self.assertRaises(ValueError):
            b.quality(x, x, y)

    def test_other_family_rejected(self):
        for f in ("ac6003", "ac6004", "ac6005", "ac7108", "../ac7101"):
            with self.assertRaises(ValueError):
                b.one(None, f, "save")

    def test_locked_roster(self):
        self.assertEqual(b.GROUPS, list(range(9, 16)))
        self.assertEqual(set(b.TURN), {"8548", "8695"})
        self.assertEqual(7*5130-sum(b.old.SIZES.values()), 9463)

    def test_bookmarks(self):
        with self.assertRaises(ValueError):
            b.metadata([dict(start_frame=0, end_frame_exclusive=1, event="ac7101_001")])

    def test_no_trust_by_label(self):
        row = dict(group=9, family="ac7101", sha256="x", evidence_sha256="y", edition="zh",
                   content_type="story", frame_count=3834, review_file="file")
        media = [dict(edition=k, family="ac7101", sha256=k, frame_count=3834, audio_profile="no_bgm",
                      automatic_qa="PASSED", human_status=b.prev.HUMAN, publish_status=b.prev.STOP,
                      frame_rate="30/1", path=k+".mp4") for k in b.LANG]
        report = dict(family="ac7101", replaces="x", old_proof="y", frames=3834, title="t", media=media,
                      human_approved=False, publishable=False, strict_no_bgm=True)
        new, change = b.replace_row(row, report, "z")
        self.assertEqual(new["review_file"], "zh.mp4")
        self.assertFalse(change["approval"])
        for bad in (dict(replaces="drift"), dict(publishable=True), dict(media=media[:2]),
                    dict(human_approved=True), dict(frames=3833)):
            with self.assertRaises(ValueError):
                b.replace_row(row, dict(report, **bad), "z")
        media[0]["audio_profile"] = "with_bgm"
        with self.assertRaises(ValueError):
            b.replace_row(row, report, "z")
