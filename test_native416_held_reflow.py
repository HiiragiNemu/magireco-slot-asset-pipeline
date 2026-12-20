import unittest

import numpy as np

from tools.frida_runtime_probe import repair_native416_held_reflow as r


class ReflowTests(unittest.TestCase):
    def test_exact_breaks_and_no_wording_change(self):
        for lang, q, src in (
            ("ja", "4342", r"二葉さな：もうこれ以上…\N家族が危ない目に\Nあっていた事すら知らないなんて嫌"),
            ("zh", "4071", r"深月菲莉希亚：在找到不会变成魔女的方法之前，\N我不会回去。"),
        ):
            plan = r.reflow(dict(edition=lang, request=q, group=26, text=src))
            self.assertEqual(plan["line_count"], 2)
            self.assertEqual(plan["content"].replace(r"\N", ""), src.replace(r"\N", ""))
        with self.assertRaisesRegex(ValueError, "wording"):
            r.reflow(dict(edition="zh", group=26, request="4071", text="不同的文字"))

    def test_same_speaker_plus_reply_has_three_stable_positions(self):
        rows = [r.reflow(dict(edition="ja", group=24, request=q, text="台詞！"))
                for q in ["4098", "4360", "4099"]]
        self.assertEqual([x["baseline"] for x in rows], [191, 191, 217])
        self.assertEqual(len({x["tag"] for x in rows}), 3)
        cues = [dict(first=a, end=b) for a, b in [(1910, 1989), (1910, 1988), (1963, 1999)]]
        windows = list(r.states(cues, 1999))
        self.assertEqual([i for i, w in enumerate(windows) if len(w) == 3], list(range(1963, 1988)))
        self.assertEqual(windows[1988], (0, 2))

    def test_box_separation_and_half_open_end(self):
        area = dict(x0=15, x1=75, y0=170, y1=190)
        row = dict(first=0, end=1, line_count=1, baseline=191)
        self.assertEqual(list(r.states([row], 2)), [(0,), ()])
        with self.assertRaisesRegex(ValueError, "overlapping"):
            r.joint((0, 1), [row, row], np.full((2, 232, 416), 126, "u1"), [area, area])

    def test_no_kuroe_or_cross_event_inference(self):
        common = dict(group=26, page="3", original="3", event="ac4902_003", request="8340", first=520, end=550)
        ja, zh = dict(common, text="黒羽：くそっ！", edition="ja"), dict(common, text="黑羽：可恶！", edition="zh")
        record = dict(common, ja=ja["text"], zh=zh["text"], base="519", new_start="520", recording="1")
        cap = dict(common, first="1", host="cap", clock="EVENT_LOCAL", sha256="2")
        glyphs = {"cap": dict(sha256="2", request="8340", label="26704_kuro_くそっ！",
                               glyph_text="False", origin="LABEL_ONLY")}
        tag = dict(event=common["event"], request_id="8340", canonical_speaker_code="kuro_black_feather",
                   code_name="26704_kuro_くそっ！", audio_sha256="1", raw_speaker_code="kuro")
        args = ja, zh, record, [cap], glyphs
        self.assertEqual(r.bind_text(*args, [tag])["speaker_override"], "kuro_black_feather")
        for changed in [dict(tag, audio_sha256="3"), dict(tag, event="ac4902_059"),
                        dict(tag, canonical_speaker_code="kuroe")]:
            with self.assertRaises(ValueError):
                r.bind_text(*args, [changed])
