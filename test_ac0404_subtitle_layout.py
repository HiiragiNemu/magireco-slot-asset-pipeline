import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac0404_subtitle_layout as a
from tools.frida_runtime_probe import transcribe_ac0404_voice_gap as gap


class VoiceEvidence(unittest.TestCase):
    def test_silence_and_spurious_eos_are_not_timestamps(self):
        data = {"sources": {"a": {"samples": 48000}}}
        groups = {k: {"a": ws} for k, ws in {"x": [], "y": [{"end": 1.01}], "z": [{"end": 1.0}]}.items()}
        self.assertEqual(a.prior.compare_end("a", groups, data),
                         {"x": "NO_WORDS", "y": "EXCEEDS_EOS", "z": "WITHIN_SOURCE"})

    def test_word_check_does_not_authorize_render_or_change_clock(self):
        doc = dict(inputs={"sources": {"q": {"samples": 48000}}, "models": {"a": {}}},
                   upload=False, human_approved=False, set_game_clock=False, render_allowed=False,
                   words={"a": {"q": [dict(word="よ", probability=0.8, start=0.9, end=1)]}},
                   end_status={"q": {"a": "WITHIN_SOURCE"}})
        a.prior.validate(doc, doc["inputs"])
        for flag in ["upload", "human_approved", "set_game_clock", "render_allowed"]:
            with self.assertRaisesRegex(ValueError, "scope"):
                a.prior.validate(doc | {flag: True}, doc["inputs"])
        with self.assertRaisesRegex(ValueError, "end status"):
            a.prior.validate(doc | dict(end_status={"q": {}}), doc["inputs"])

    def test_catalog_match_inside_sound_label_is_not_glyph_evidence(self):
        old = "今日はポイント１０倍デー"
        label = "16006_yac_家族会議_"+old+"-"
        body = ("<"+gap.BLANK+">").encode()
        key = b"reqSound"+bytes(4)+label.encode()
        self.assertEqual(gap.classify(body+key, old, 0, label), ("LABEL_IN_CATALOG", -1))
        self.assertEqual(gap.classify(body+key, gap.BLANK, 0, label), ("EMPTY_LAYER", -1))
        with self.assertRaisesRegex(ValueError, "independent"):
            gap.classify(body+key, old, 1, label)
        with self.assertRaisesRegex(ValueError, "call count"):
            gap.classify(body+key+key, old, 0, label)
        with self.assertRaisesRegex(ValueError, "inference"):
            gap.classify(body+key, old+"よ", 0, label)
        self.assertEqual(gap.classify(old.encode()+key, old, 5, label), ("GLYPH_TEXT", 0))
        self.assertEqual(gap.classify(old.encode(), old, 5, ""), ("GLYPH_TEXT", 0))

    def test_suffix_variants_never_change_multiplier(self):
        self.assertEqual(a.compare("3052", "今日はポイント１０倍デー", ["今日はポイント10倍デーよ!"]),
                         "CHECK_ENDING")
        self.assertEqual(a.compare("3051", "今日はポイント５倍デーよ", ["今日はポイント5倍だよ。"]),
                         "CHECK_ENDING")
        with self.assertRaisesRegex(ValueError, "multiplier"):
            a.compare("3051", "今日はポイント５倍デーよ", ["今日はポイント3倍だよ"])
        self.assertEqual(a.compare("3055", "気合を入れていくわよ", ["気合を入れていくわよ！"]), "NORMALIZED")
        with self.assertRaisesRegex(ValueError, "discrepancy"):
            a.compare("3055", "気合を入れていくわよ", ["調整屋に行くわよ"])
        self.assertEqual(a.compare("3446", "いぇい", ["イエーイ!", "イェーイ!"]), "SHOUT_VARIANT")

    def test_ass_grid_every_frame_including_ends(self):
        for frame in range(2286):
            h, m, rem = a.stamp(frame).split(":")
            sec, cs = rem.split(".")
            total = ((int(h)*60+int(m))*60+int(sec))*100+int(cs)
            self.assertEqual((total*30+99)//100, frame)

    def test_neither_reply_moves_after_previous_actor_exits(self):
        shots = [dict(first=508, end=end, position=key, speaker=speaker, ja=who)
                 for end, key, speaker, who in [(541, "left", "fer", "深月フェリシア：いぇい！"),
                                               (536, "right", "tur", "由比鶴乃：いぇ～い！")]]
        text = a.ass(shots, "ja").decode()
        self.assertIn(r"{\an3\pos(198,219)}深月フェリシア", text)
        self.assertIn(r"{\an1\pos(218,219)}由比鶴乃", text)
        self.assertEqual(text.count("0:00:16.93,"), 2)
        self.assertIn("0:00:18.03,Native,fer", text)
        self.assertIn("0:00:17.86,Native,tur", text)

    def test_outlines_count_as_ink(self):
        mask = np.array([[126, 127], [126, 126]], np.uint8)
        row = np.full_like(mask, 126)
        a.compose(row, mask)
        a.compose(row, np.array([[125, 126], [126, 126]], np.uint8))
        with self.assertRaisesRegex(ValueError, "overlapping glyphs"):
            a.compose(row, mask)
