import io
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_first_watch_burns as audit


class BurnGrid(unittest.TestCase):
    def setUp(self):
        self.base = np.full((4, audit.H, audit.W), 126, "u1")
        self.target = self.base.copy()
        self.target[1:3, 10:14, 24:34] = 17
        self.counts = np.array([0, 1, 2, 0])

    def test_match_weak_double_and_inactive(self):
        metrics = audit.analyze(self.base, self.target, self.target, self.counts)
        expected = [False, True, True, False]
        self.assertEqual(audit.assert_metrics(metrics).tolist(), expected)
        track = [dict(first=1, end=3, lost=0, text="first", family="family", page="1"),
                 dict(first=2, end=3, lost=0, text="second", family="family", page="2")]
        counts, slots = audit.cues(track, 4)
        self.assertEqual(counts.tolist(), self.counts.tolist())
        self.assertEqual(slots[-1]["start_ms"], 66)
        total, spans, flagged = audit.report_frames(1, "ja", metrics,
            dict(ref_ja="a", ja="b", none="c"), track, {"active": "0"}, {"active": "2", "overlap": "1"})
        self.assertEqual((total["weak"], spans[2]["pages"], flagged[0]["frames"]), (2, "1|2", 2))

    def test_missed_and_lingering_page_rejected(self):
        for wrong in (self.base, np.roll(self.target, 1, 0), np.roll(self.target, 2, 2)):
            with self.assertRaisesRegex(ValueError, "mismatched"):
                audit.assert_metrics(audit.analyze(self.base, self.target, wrong, self.counts))
        leak = self.target.copy()
        leak[3] = self.target[1]
        with self.assertRaisesRegex(ValueError, "residual"):
            audit.assert_metrics(audit.analyze(self.base, self.target, leak, self.counts))

    def test_unexpected_clock_and_offscreen_rejected(self):
        with self.assertRaisesRegex(ValueError, "boundary"):
            audit.analyze(self.base, self.target, self.target, np.ones(4))
        for end, lost in [(5, 0), (3, 2)]:
            with self.assertRaisesRegex(ValueError, "outside"):
                audit.cues([dict(first=1, end=end, lost=lost, text="a")], 4)

    def test_partial_decoder_output(self):
        with self.assertRaisesRegex(ValueError, "short read"):
            audit.read(io.BytesIO(self.base.tobytes()[:-1]), 4, 1)
        self.assertEqual(audit.read(io.BytesIO(self.base.tobytes()), 2, 2).shape, (2, 2, 80, 416))
