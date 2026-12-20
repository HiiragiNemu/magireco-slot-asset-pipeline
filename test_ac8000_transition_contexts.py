import unittest

from tools.frida_runtime_probe import audit_ac8000_transition_contexts as audit


class TransitionContextTests(unittest.TestCase):
    def test_primary_extent_does_not_invent_loop(self):
        z = dict(first="0", end="80", identity="x", width="416", height="232")
        self.assertEqual(audit.exposures(88, 205, 95, [z]),
                         dict(in_primary=7, past_primary=110, no_direct_416=7, direct_416=0, multiple_416=0))
        self.assertEqual(audit.exposures(88, 205, 80, [z])["past_primary"], 117)

    def test_omit_unknown_and_subscreen(self):
        z = dict(first="0", end="6", identity="x", width="416", height="232")
        views = [z, dict(z, first="3"), dict(z, end="9", identity=""), dict(z, end="9", width="192")]
        self.assertEqual(audit.exposures(1, 10, 9, views),
                         dict(in_primary=8, past_primary=1, no_direct_416=3, direct_416=2, multiple_416=3))
        with self.assertRaises(ValueError):
            audit.exposures(1, 2, 1, [dict(z, first="6")])

    def test_first_visible_is_not_audio_trigger(self):
        first = 85
        cut = dict(cut="ac8000_003", cut_offset=str(first), cut_frames="120", role="secondary")
        host = dict(host="T", loop="60", frames="120", cut_offset="85", start="85", status="STRUCTURAL_KEY",
                    layout_delta="0", calls="1", flags="[0, 3, 1]", fields="[0,119,0,119,0,119,-1]", role="secondary")
        a = dict(identity="patch:1717", source="T", authored="T", host="T", role="secondary", blend="0",
                 opacity="1.0", xy="[512,288]", width="416", height="232", layout_frames="60",
                 source_frames="60", first="85", end="145")
        b = dict(a, identity="patch:1718", source="LP", authored="LP", first="145", end="205")
        sources = {i["identity"]: dict(opaque="0", max_coverage="2000", name=i["source"], frames="60",
                                       first_visible="3") for i in [a, b]}
        self.assertEqual(audit.verify_marker(cut, host, [b, a], sources), (88, 205))
        with self.assertRaises(ValueError):
            audit.verify_marker(cut, dict(host, start="88"), [b, a], sources)
