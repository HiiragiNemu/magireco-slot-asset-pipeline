import unittest

import numpy as np

from tools.frida_runtime_probe import repair_ac0917_caption_fields as a


class SpeechFields(unittest.TestCase):
    def test_only_first_5369_page_loses_echo(self):
        for lang, before, after, continuation in (
                ("ja", "里見灯花：かつて希望をいだきいつか", "里見灯花：かつて希望をいだき",
                 "里見灯花：いつか絶望を振りまく魔法少女のみんな"),
                ("zh", "里见灯花：曾经怀抱希望，终有一天", "里见灯花：曾经怀抱希望，",
                 "里见灯花：终有一天却会散播绝望的魔法少女们")):
            self.assertEqual(a.fix_line(lang, "5369", "1", before), after)
            self.assertEqual(a.plain(a.fix_line(lang, "5369", "2", continuation)), continuation)
            self.assertEqual(a.fix_line(lang, "5371", "2", before), before)
            with self.assertRaisesRegex(ValueError, "wording"):
                a.fix_line(lang, "5369", "1", after)

    def test_wrap_does_not_change_words(self):
        s = r"里見灯花：そう\N魔法少女はマギウスによって救われるの！"
        fixed = a.fix_line("ja", "5370", "2", s)
        self.assertNotEqual(fixed, s)
        self.assertEqual(a.plain(fixed), a.plain(s))
        with self.assertRaisesRegex(ValueError, "wrap"):
            a.fix_line("ja", "5370", "2", "unexpected")

    def test_exact_padded_probe_not_a_visual_guess(self):
        full = np.full((80, 832), 126, np.uint8)
        full[50:60, 200:720] = 220
        native = full[:, 208:624].copy()
        box = a.measure(native, full, 208)
        self.assertEqual((box["x0"], box["x1"], box["lost"]), (-8, 512, 1040))
        native[55, 174] = 221
        with self.assertRaisesRegex(ValueError, "centre"):
            a.measure(native, full, 208)
        full[56, 0] = 22
        with self.assertRaisesRegex(ValueError, "clipped"):
            a.measure(full[:, 208:624], full, 208)

    def test_sidecar_time_or_text_drift_rejected(self):
        rows = [dict(request="5369", page="1", new_start="176", new_end="242",
                     ja_sha256=a.sha("里見灯花：かつて希望をいだきいつか".encode()))]
        source = ("Style: Default,MS Gothic,22,X,2,10,10,10,1\n"
                  "Dialogue: 0,0:00:05.86,0:00:08.06,Default,,0,0,0,,里見灯花：かつて希望をいだきいつか\n").encode()
        with self.assertRaisesRegex(ValueError, "time or text"):
            a.correct(source, "ja", [dict(rows[0], new_end="243")])
        with self.assertRaisesRegex(ValueError, "time or text"):
            a.correct(source, "ja", [dict(rows[0], ja_sha256="changed")])
