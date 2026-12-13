import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac4902_loop_splices as job


class LoopSplices(unittest.TestCase):
    def setUp(self):
        self.raw = np.zeros((310401, 2), dtype="<f4")
        self.raw[272959, 0] = 1e-10
        self.mixed = self.raw[:-1].copy()
        self.cue = dict(unit="ac4902_020", event="ac4902_020", request=1689, sound=8153,
                        bus="SE", source=job.SE, start=1600, end=312000)

    def test_parent_includes_five_frames_of_loop_not_silence_trim(self):
        q = job.zero_tail(self.raw, self.mixed, self.cue, 1600, 181)
        self.assertEqual((q["keep"], q["strip"], q["last_nonzero"]), (289600, 20800, 272959))
        self.assertEqual(q["raw_tail_sha"], q["stripped_sha"])
        q = job.relocate(self.cue, 1, 181, 5)
        self.assertEqual((q["start"], q["end"]), (8000, 297600))

    def test_tail_requires_raw_mixed_and_extra_sample(self):
        for wave, k in ((self.raw, 289600), (self.mixed, -1), (self.raw, 310400)):
            wave[k, 1] = 1e-20
            with self.assertRaises(ValueError):
                job.zero_tail(self.raw, self.mixed, self.cue, 1600, 181)
            wave[k, 1] = 0
        self.mixed[-1, 0] = -0.
        with self.assertRaises(ValueError):
            job.zero_tail(self.raw, self.mixed, self.cue, 1600, 181)

    def test_no_generic_silence_trimming(self):
        for change in (dict(request=892), dict(sound=8150), dict(source="x"), dict(bus="VOICE"),
                       dict(unit="ac4902_025"), dict(start=1601), dict(end=311999)):
            q = dict(self.cue, **change)
            with self.assertRaises(ValueError):
                job.zero_tail(self.raw, self.mixed, q, 1600, 181)
            with self.assertRaises(ValueError):
                job.relocate(q, 1, 181, 5)
        with self.assertRaises(ValueError):
            job.zero_tail(self.raw, self.mixed, self.cue, 1600, 176)

    def test_rebuild_caption_clock_and_keep_identity(self):
        page = dict(unit="ac4902_059", start=1512, end=1542, request=8340, zh="黑羽：可恶！")
        q = job.relocate(page, 1512, 30, 1486, caption=True)
        self.assertEqual((q["zh"], q["start"], q["end"], q["start_cs"], q["end_cs"]),
                         (page["zh"], 1486, 1516, 4953, 5053))
        with self.assertRaises(ValueError):
            job.relocate(page, 1512, 29, 1486, caption=True)

    def test_last_graph_frame_is_not_last_padding_frame(self):
        a = np.array([[1], [2], [2], [2]], dtype="u1")
        b = np.array([[1], [2], [7], [7]], dtype="u1")
        self.assertEqual(job.terminal(a, b, 3)["last_mae"], 5)
        self.assertEqual(job.terminal(a[:3], b[:3], 3)["last_mae"], 5)
        for pair in ((a, a), (a, b[:-1]), (b, a)):
            with self.assertRaises(ValueError):
                job.terminal(*pair, 3)
        b[-1] = 6
        with self.assertRaises(ValueError):
            job.terminal(a, b, 3)

    def test_offset_not_rounded_to_frames(self):
        cue = dict(self.cue, request=1707, start=41920, end=50000)
        q = job.relocate(cue, 1, 181, 8)
        self.assertEqual(q["start"]-8*1600, 40320)
        with self.assertRaises(ValueError):
            job.relocate(cue, 27, 181, 8)


if __name__ == "__main__":
    unittest.main()
