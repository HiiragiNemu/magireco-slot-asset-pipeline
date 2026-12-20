import json
import unittest

from tools.frida_runtime_probe import audit_native416_pending_sound_clocks as audit


class ClockTests(unittest.TestCase):
    def test_primary_can_be_second(self):
        self.assertEqual(audit.scene_role("1", "0"), "secondary")
        self.assertEqual(audit.scene_role("1", "1"), "primary")
        self.assertEqual(audit.scene_role("0", "0"), "primary")
        with self.assertRaises(ValueError):
            audit.scene_role("2", "1")

    def test_no_cross_event_borrowing_or_local_zero(self):
        cut = dict(family="ac4911", event="ac4911_003", role="primary", cut_offset="0", cut_frames="240",
                   sha256="cut", address="a")
        host = dict(cut, host="speaker", status="NO_KEY", sha256="host", start="", key_offset="", calls="1")
        cue = dict(family="ac4911", event=cut["event"], host="speaker", type3_address="a", type3_sha256="cut",
                   parent_frames=240, comparison="NO_INLINE_KEY", motion=None, predicted_frame="")
        self.assertIsNone(audit.primary_frame(cue, host, cut))
        for change in (dict(start="0"), dict(start="6", event="ac4911_001"), dict(address="b")):
            with self.assertRaises(ValueError):
                audit.primary_frame(cue, dict(host, **change), cut)
        fields = [6, 35, 6, 35, 6, 35, -1]
        host.update(key_offset="20", status="STRUCTURAL_KEY", start="6", fields=json.dumps(fields), flags="[0,2,0]")
        cue.update(comparison="SAME_START", predicted_frame=6, motion=dict(fields=fields, flags=[0, 2, 0], offset=20))
        self.assertEqual(audit.primary_frame(cue, host, cut), 6)
        with self.assertRaises(ValueError):
            audit.primary_frame(dict(cue, type3_sha256="other"), host, cut)

    def test_natural_stop_is_not_a_playback_claim(self):
        self.assertEqual(audit.bounds(None, 58919, 247, 247)["past_primary"], "")
        self.assertEqual(audit.bounds(0, 1600, 1, 1)["timing"], "INSIDE_BOUNDS_ONLY")
        self.assertEqual(audit.bounds(0, 1601, 1, 1)["past_own_cut"], 1)
        tail = audit.bounds(315*1600, 423973, 401, 575)
        self.assertEqual((tail["past_primary"], tail["past_own_cut"]), (286373, 7973))
        self.assertEqual(audit.bounds(35*1600, 190747, 65, 65)["past_primary"], 142747)

    def test_ambiguous_event_is_not_last_writer_wins(self):
        a = dict(event="name", address="a", host="one")
        b = dict(a, host="two")
        with self.assertRaises(ValueError):
            audit.unique([a, b], "event", "address")
        self.assertEqual(len(audit.unique([a, b], "event", "address", "host")), 2)
