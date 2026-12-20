from unittest import TestCase

import numpy as np

from tools.frida_runtime_probe import audit_ac5102_prompt_identity as prompt


class PromptTests(TestCase):
    def test_match_is_not_an_alias(self):
        x = np.random.default_rng(42).standard_normal((3000, 2))
        result = prompt.compare(x, x[70:]*.75)
        self.assertEqual(-70, result["lag"])
        self.assertEqual(1, result["cosine"])
        self.assertEqual(.75, result["gain"])
        self.assertFalse(result["full_equal"] or result["shift_or_merge"])
        self.assertEqual(70, prompt.compare(x[70:], x)["lag"])

    def test_both_channels_and_edges(self):
        x = np.random.default_rng(123).standard_normal((3000, 2))
        y = x.copy()
        y[0, 1] += .2
        result = prompt.compare(x, y)
        self.assertEqual(0, result["last_over_1e_4"])
        self.assertFalse(result["full_equal"])
        self.assertTrue(prompt.compare(x, x)["full_equal"])
        with self.assertRaises(ValueError):
            prompt.compare(x, x*0)

    def test_hidden_luma_not_a_visible_difference(self):
        a = np.zeros((2, 4), dtype="u1")
        frame = np.ones((2, 6), dtype="u1")
        self.assertEqual(0, prompt.visible(frame, a, frame*250, a)["significant"])
        b = a.copy()
        b[1, 0] = 170
        self.assertEqual(1, prompt.visible(frame, a, frame, b)["alpha"])
        self.assertEqual(1, prompt.visible(frame, b, frame*250, b)["luma"])

    def test_button_restart_and_offset(self):
        entry, cycle = "patch:1736", "patch:1737"
        records = {entry: (None, None, list(range(36))), cycle: (None, None, list(range(36, 84)))}
        common = dict(role="BUTTON", host="ac8002_chance_btn_osite", parent_frames="95")
        spans = [dict(common, source=entry, ticks="36", runs="[[10,46,0]]"),
                 dict(common, source=cycle, ticks="49", runs="[[46,94,0],[94,95,0]]")]
        site = dict(frame="10", frames="95", button="oshite_001", se_request="451")
        self.assertEqual(prompt.sel.digest((10, list(range(84))+[36])), prompt.clock(site, spans, records))
        spans[1]["runs"] = "[[46,94,0],[94,95,1]]"
        with self.assertRaises(ValueError):
            prompt.clock(site, spans, records)
