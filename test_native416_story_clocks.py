import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_story_clocks as c


class Clocks(unittest.TestCase):
    def setUp(self):
        self.x = np.random.default_rng(42).normal(size=(2305, 2)).astype("f")
        self.row = dict(bus="VOICE", sample=1300, samples=len(self.x), demux_delta=-128,
                        request="8460", rounding=-16)

    def delayed(self, k):
        buf = np.zeros((6000, 2), "f")
        buf[1300+k:1300+k+len(self.x)] = self.x*.6
        return buf

    def test_noncircular_lag(self):
        for lag in (-501, -1, 0, 223, 239, 255, 509):
            self.assertEqual(c.alignment(self.delayed(lag), self.x, 1300), (lag, 1))

    def test_bad_windows(self):
        for t in (-12, 100, 5500):
            with self.assertRaises(ValueError):
                c.alignment(self.delayed(0), self.x, t)
        with self.assertRaises(ValueError):
            c.alignment(self.delayed(512), self.x, 1300)

    def test_silence_has_no_clock(self):
        with self.assertRaises(ValueError):
            c.alignment(self.delayed(0), self.x*0, 1300)

    def test_different_targets(self):
        self.assertEqual(c.measure(self.delayed(223), self.row, self.x, True)["slice_samples"], len(self.x)-128)
        self.assertEqual(c.measure(self.delayed(0), self.row, self.x, False)["slice_samples"], len(self.x))
        for lag, old in ((239, True), (223, False), (1, False)):
            with self.assertRaises(ValueError):
                c.measure(self.delayed(lag), self.row, self.x, old)

    def test_reference_selection(self):
        bed = np.zeros((96000, 2), "f")
        speech = bed.copy()
        speech[24000:36000] = .7
        bed[24000:36000] = .8
        bed[48000:60000] = .1
        self.assertEqual(c.anchor(bed, speech)[1], 48000)

    def test_missing_parents(self):
        t = dict(event_global_start_resolved=True, timing_scope=c.SCOPE, z2d_name="z",
                 event_global_start_frame=100, voice_request_id="8491", start_ms=3333, end_ms=3833)
        h = dict(host="z", fields="[100,129]", status="STRUCTURAL_KEY", cut_offset="0", cut_frames="2550", calls="1")
        self.assertEqual(c.page_span(t, h), (100, 130, 115))
        for z in [dict(timing_scope="child"), dict(event_global_start_resolved=False), dict(start_ms=3334)]:
            with self.assertRaises(ValueError):
                c.page_span(dict(t, **z), h)
        for key, value in (("fields", "[100,130]"), ("cut_offset", "1"), ("calls", "0")):
            with self.assertRaises(ValueError):
                c.page_span(t, dict(h, **{key: value}))

    def test_ordinary_end(self):
        t = dict(event_global_start_resolved=True, timing_scope=c.SCOPE, z2d_name="z", event_global_start_frame=2,
                 voice_request_id="", start_ms=67, end_ms=3167, event_global_end_frame_exclusive=95)
        host = dict(host="z", fields="[2,94]", status="STRUCTURAL_KEY", cut_offset="0", cut_frames="2550", calls="0")
        self.assertEqual(c.page_span(t, host), (2, 95, 95))
        with self.assertRaises(ValueError):
            c.page_span(dict(t, end_ms=3200), host)

    def test_roster(self):
        self.assertEqual(len(c.EVENTS), 14)
        self.assertEqual(sum(c.old.SIZES.values()), 26447)
        self.assertEqual(set(c.FAMILIES), {f"ac710{i}" for i in range(1, 8)})
