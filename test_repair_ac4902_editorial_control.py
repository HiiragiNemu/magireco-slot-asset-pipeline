import unittest

import numpy as np

from tools.frida_runtime_probe import repair_ac4902_editorial_control as job


class Ac4902ControlTests(unittest.TestCase):
    def test_period_uses_first_source_sample_not_last_image(self):
        seq = [[(4048, j % 29, 1, ())] for j in range(232)]
        job.check_cycle(seq, 4048, 0, 29, 232)
        seq[29] = seq[28]
        with self.assertRaises(ValueError):
            job.check_cycle(seq, 4048, 0, 29, 232)

    def test_competing_layer_not_replaced(self):
        seq = [[(4056, j, 1, ()), (1, 0, 1, ())] for j in range(5)]
        with self.assertRaises(ValueError):
            job.check_cycle(seq, 4056, 0, 60, 5)

    def test_no_frozen_loop_passes_luma_check(self):
        y = (np.arange(319, dtype="i4") % 2 * 255).astype("u1")[:, None, None]
        film = np.repeat(y[..., None], 3, axis=3)
        spans = [dict(first=1, end=319, restored=318)]
        self.assertEqual(job.check_loops(film, y, spans)["frames"], 318)
        with self.assertRaises(ValueError):
            job.check_loops(film, np.zeros_like(y), spans)
        with self.assertRaises(ValueError):
            job.check_loops(np.zeros_like(film), np.zeros_like(y), spans)

    def setUp(self):
        self.lines = ["[Events]"]
        self.pages = []
        for i in range(1, 41):
            label = "按下去！" if i in (7, 17, 22) else str(i)
            self.lines.append(f"Dialogue: 0,0,0,Default,,0,0,0,,{label}")
            if i not in (17, 22):
                self.pages.append(dict(original_page=i, request=8209 if i == 7 else 0, zh=label,
                                       start=3*i, end=3*i+1, start_cs=i*10, end_cs=i*10+3))

    def test_skip_only_two_verified_button_duplicates(self):
        adjusted = job.rewrite(self.lines, self.pages, "zh").decode("utf-8-sig")
        self.assertEqual(adjusted.count("Dialogue: "), 38)
        self.assertEqual(adjusted.count("按下去！"), 1)
        self.assertIn("0:00:00.70,0:00:00.73", adjusted)
        with self.assertRaises(ValueError):
            job.rewrite(self.lines, self.pages[:-1], "zh")
        self.lines[17] += "！"
        with self.assertRaises(ValueError):
            job.rewrite(self.lines, self.pages, "zh")

    def test_caption_clock_and_wording_are_separate_gates(self):
        self.pages[0]["end_cs"] += 1
        with self.assertRaises(ValueError):
            job.rewrite(self.lines, self.pages, "zh")
        self.pages[0]["end_cs"] -= 1
        self.pages[0]["zh"] = "wrong speaker"
        with self.assertRaises(ValueError):
            job.rewrite(self.lines, self.pages, "zh")


if __name__ == "__main__":
    unittest.main()
