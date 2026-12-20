import unittest

from tools.frida_runtime_probe import audit_ac1101_first_watch_repeats as audit


class OpeningRepeats(unittest.TestCase):
    def test_self_matches_do_not_become_chapters(self):
        self.assertEqual(audit.split_matches(["a"]*34+["b"]*85, [0, 34]), [])

    def test_keep_only_full_signature_repeats(self):
        sequence = [(str(i), "voice1", "same") for i in range(24)]
        self.assertEqual(audit.split_matches(sequence*2, [0, 24]), [(0, 24, 24)])
        sequence2 = sequence[:11]+[(str(i), "voice2", "same") for i in range(11, 24)]
        self.assertEqual(audit.split_matches(sequence+sequence2, [0, 24]), [])

    def test_no_alias_for_same_label_different_pcm(self):
        voices = [dict(event=e, request=q, source_sha256=q, pcm_sha256=q, local=48000, bus="VOICE")
                  for e, q in zip(audit.INTRO, ("8369", "8369", "8373", "8373"))]
        audit.title_voices(voices)
        for z in voices:
            z["pcm_sha256"] = "same"
        with self.assertRaisesRegex(ValueError, "voice variants"):
            audit.title_voices(voices)

    def test_decline_conflicting_route_bindings(self):
        events = [dict(family="ac1101", event=e, selector_visits="53:0:2") for e in audit.INTRO]
        with self.assertRaisesRegex(ValueError, "slot repeated"):
            audit.routes(events, [])
