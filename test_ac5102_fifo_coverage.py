import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac5102_fifo_coverage as q


class TestFifoCoverage(unittest.TestCase):
    def test_silence_is_not_full_equality(self):
        a = np.zeros((500, 2))
        b = np.zeros((300, 2))
        self.assertFalse(q.differences(a, b)["wave_equal"])
        b[0, 1], b[127, 0] = 0.1, 0.2
        got = q.differences(a, b)
        self.assertEqual((got["different"], got["first"], got["end_exclusive"], got["a_extra"]), (2, 0, 128, 200))
        b[4, 0] = np.nan
        with self.assertRaises(ValueError):
            q.differences(a, b)

    def inputs(self, slot):
        sites = [dict(request=k, event="f", slot=slot, parent_end=100, start=0, prefix_under_test=0,
                      condition="TIE_UNRESOLVED", bus="SE", samples=n, source_sha256=k)
                 for k, n in zip("xy", [80, 120])]
        pair = dict(event="f", slot=slot, a_request="x", b_request="y", bus="SE", kind="TIED_PLAY_NO_WINNER",
                    a_order="9", b_order="10", a_start="0", b_start="0", a_sha256="x", b_sha256="y")
        tie = dict(event="f", slot=slot, conditional="y", device_observed="False", release="False",
                   a_sha256="x", b_sha256="y")
        return sites, pair, tie

    def test_counterfactual_limits_not_decisions(self):
        sites, pair, tie = self.inputs("4")
        voice = dict(sites[0], bus="VOICE", slot="8", condition="FITS", prefix_under_test=80, request="v")
        sites.append(voice)
        links = q.link(sites, [pair], [tie])
        for rule, expected in [("UNRESOLVED", [0, 0]), ("LAST_PENDING", [0, 100]),
                               ("FIRST_ONLY", [80, 0]), ("BOTH_BOUND", [80, 100])]:
            self.assertEqual([x["prefix_under_test"] for x in q.project(sites, links, rule)], expected+[80])
        self.assertEqual(sites[1]["prefix_under_test"], 0)

    def test_reject_wrong_slot_or_role(self):
        sites, pair, tie = self.inputs("4")
        for update in (dict(slot="3"), dict(conditional="x"), dict(a_sha256="y"), dict(release="True")):
            with self.assertRaises((ValueError, KeyError)):
                q.link(sites, [pair], [dict(tie, **update)])
        with self.assertRaises(ValueError):
            q.link(sites+sites[:1], [pair], [tie])
        with self.assertRaises(ValueError):
            q.link([dict(sites[0], bus="VOICE"), sites[1]], [pair], [tie])
