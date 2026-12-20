import unittest

from tools.frida_runtime_probe import audit_native416_news_caption_trials as news


class NewsCaptionTrials(unittest.TestCase):
    def setUp(self):
        self.z = dict(event="a", request="r", first=121, trial_end=185, chapter_end=188,
                      voice_sha256="hash", voice_samples=102399, trial_slack=1, end=186,
                      page=1, ja_sha256="ja", zh_sha256="zh")
        self.v = dict(original="a", unit="b", start=120, end=188, out=20, stop=88, role="SHARED_BODY")
        self.q = dict(unit="b", request="r", sha256="hash", bus="VOICE", first=33600, end=135999)

    def test_derives_time_from_body_not_prefixed_event(self):
        x = news.mapped(self.z, self.v, self.q)
        self.assertEqual((x["mapped_first"], x["mapped_end"], x["keep"]), (21, 85, False))
        for bad in (dict(start=100), dict(out=0, stop=68), dict(end=187), dict(original="wrong")):
            with self.assertRaises(ValueError):
                news.mapped(self.z, self.v | bad, self.q)

    def test_sample_level_alignment(self):
        for bad in (dict(first=33601), dict(end=136000), dict(sha256="other"), dict(bus="SE")):
            with self.assertRaises(ValueError):
                news.mapped(self.z, self.v, self.q | bad)

    def test_merge_requires_every_language(self):
        x = news.mapped(self.z, self.v, self.q)
        direct = dict(x, keep=True, source="b")
        ref = dict(b=dict(start="21", end="85", request="r", ja_sha256="ja", zh_sha256="zh"))
        self.assertEqual(news.merge([x, direct], ref), [direct])
        for bad in (dict(zh_sha256="other"), dict(mapped_end=86), dict(request="different")):
            with self.assertRaises(ValueError):
                news.merge([x | bad, direct], ref)


if __name__ == "__main__":
    unittest.main()
