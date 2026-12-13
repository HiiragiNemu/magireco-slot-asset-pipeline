import unittest

import numpy as np

from tools.frida_runtime_probe import repair_ac4901_editorial_control as job


class ControlTests(unittest.TestCase):
    def test_alias_points_to_retained_loop_with_matching_key(self):
        a = dict(unit="a", target=10, local=5, stack="x", witness="a", direct=True)
        b = dict(a, unit="b", direct=False)
        self.assertEqual(job.layer_indices([a, b]), [10])
        for k, v in (("witness", "b"), ("local", 6), ("stack", "y"), ("target", 11), ("direct", True)):
            with self.assertRaises(ValueError):
                job.layer_indices([a, dict(b, **{k: v})])

    def test_no_hidden_restart_or_self_comparison(self):
        film = np.array([0, 5, 10, 15], dtype="u1")[:, None, None, None].repeat(3, axis=3)
        y = film[..., 0]
        indices = [1, 2, 3]
        old = {t: film[t-1] for t in indices}
        self.assertEqual(job.compare(y, film, indices, old)["high_delta"], 3)
        with self.assertRaises(ValueError):
            job.compare(y-3, film, indices, old)
        with self.assertRaises(ValueError):
            job.compare(y, film, indices, {t:film[t] for t in indices})

    def setUp(self):
        self.lines = ["[Events]"]
        self.pages = []
        missing = [7, *range(10, 15), *range(27, 33), *range(45, 50)]
        for i in range(1, 57):
            label = "按下去！" if i in missing+[50, 8] else str(i)
            self.lines.append(f"Dialogue: 0,0,0,Default,,0,0,0,,{label}")
            if i not in missing:
                self.pages.append(dict(original_page=i, event=job.edit.BUTTON if i == 50 else "u",
                                       zh=label, start=3*i, end=3*i+1, start_cs=i*10, end_cs=i*10+3))

    def test_equal_wording_different_button_kept(self):
        text = job.rewrite(self.lines, self.pages, "zh").decode("utf-8-sig")
        self.assertEqual(text.count("按下去！"), 2)
        self.assertEqual(text.count("Dialogue:"), 39)
        self.lines[7] += "！"
        with self.assertRaises(ValueError):
            job.rewrite(self.lines, self.pages, "zh")

    def test_event_text_and_time_must_agree(self):
        for k, v in (("start_cs", 11), ("zh", "other"), ("original_page", 7),
                     ("event", job.edit.BUTTON)):
            with self.assertRaises(ValueError):
                job.rewrite(self.lines, [dict(self.pages[0], **{k: v})]+self.pages[1:], "zh")


if __name__ == "__main__":
    unittest.main()
