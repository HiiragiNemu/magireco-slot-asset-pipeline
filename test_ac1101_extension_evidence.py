import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac1101_extension_evidence as ext


class ExtensionEvidence(unittest.TestCase):
    def test_silence_inside_stem_is_not_a_suffix(self):
        ticks = [dict(reason=x) for x in ("STEM", "IDLE", "STEM", "IDLE", "IDLE")]
        ext.classify(ticks)
        self.assertEqual([x["reason"] for x in ticks],
                         ["STEM", "INTERIOR_GAP", "STEM", "GUARD", "REDUNDANT_SUFFIX"])

    def test_signal_end_not_file_end(self):
        a = np.zeros((50, 2), "<f4")
        a[4:17, 1] = -0.025
        self.assertEqual(ext.measure(a)["end"], 17)
        self.assertEqual(ext.measure(a)["nonzero"], 13)
        self.assertIsNone(ext.measure(a[:0])["end"])

    def test_separate_overlay_clock_prevents_silent_trim(self):
        z = dict(out=50, local=30, event="a", rgb="k", text=ext.prior.EMPTY, basis=ext.OUTSIDE)
        x = dict(default_draw="True", role="screen_overlay", event="a", scene="b", runs="[[28,31,0]]", identity="p")
        result = ext.inspect_tick(z, dict(z, local=29), [x], [], [], dict(parent=30, first_pass=25))
        self.assertEqual(result["reason"], "SECONDARY")
        self.assertTrue(result["held"])

    def test_cancelled_mix_does_not_authorize_cut(self):
        z = dict(out=50, local=30, event="a", rgb="k", text=ext.prior.EMPTY, basis=ext.OUTSIDE)
        sources = [("SE", "1"), ("SE", "2")]
        item = ext.inspect_tick(z, dict(z, local=29), [], [], sources, dict(parent=30, first_pass=25))
        self.assertEqual(item["reason"], "STEM")
        self.assertEqual(item["se"], "1|2")
        with self.assertRaisesRegex(ValueError, "continuous"):
            ext.inspect_tick(z, dict(z, event="b", local=29), [], [], [], dict(parent=30, first_pass=25))
