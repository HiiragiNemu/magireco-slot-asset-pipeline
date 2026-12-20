import json
import unittest

from tools.frida_runtime_probe import audit_ac5102_listening_ledger as q


class ListeningDraftTest(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(q.DRAFT.read_bytes())
        self.keys = {x["request"]: dict(x) for x in self.doc["lines"]}

    def test_family_scope(self):
        index = q.lines(self.doc, self.keys)
        self.assertEqual(len(index), 88)
        self.assertIn("4346", index)
        self.assertNotEqual(index["2439"]["sha256"], index["2440"]["sha256"])
        self.assertEqual(index["2439"]["ja"], index["2440"]["ja"])
        self.assertIn("負けるもんか", index["7840"]["ja"])
        self.assertTrue(index["7064"]["ja"].endswith("私！"))
        self.assertEqual(q.sha(q.DRAFT.read_bytes().replace(b"\r\n", b"\n")), q.TEXT)

    def test_fail_closed(self):
        for k, v in (("ja", ""), ("zh", q.gaps.BLANK), ("sha256", "0"*64), ("sound_id", "0"),
                     ("event", "ac5102_158"), ("zh", "{xx}"), ("request", "4346")):
            with self.subTest(field=k), self.assertRaises(ValueError):
                q.lines(dict(self.doc, lines=[dict(self.doc["lines"][0], **{k: v})]+self.doc["lines"][1:]), self.keys)
        with self.assertRaises(ValueError):
            q.lines(dict(self.doc, status="APPROVED"), self.keys)

    def test_plain_numeric_label_needs_button_binding(self):
        source = dict(slot="29", label="15100", sound_id="15100", request="2439", sha256="x", origin="primary")
        b = dict(speaker_code="iro", button="oshite_001", voice_request="2439", voice_sha256="x")
        h = "cap5102_iro_oshite_001"
        self.assertEqual(q.speaker(source, h, b), "iro")
        for a in (dict(voice_sha256="other"), dict(voice_request="2440"), dict(speaker_code="hom")):
            with self.assertRaises(ValueError):
                q.speaker(source, h, dict(b, **a))

    def test_local_abbreviations_only(self):
        for label, code, host in [("18203_sana_AT_x", "sana", "san"), ("24892_mami_AT_x", "mami", "mam")]:
            x = dict(slot="8", label=label, sound_id=label.split("_")[0], origin="primary")
            self.assertEqual(q.speaker(x, f"cap5102_magiatc_{host}_024", None), code)
            with self.assertRaises(ValueError):
                q.speaker(x, "cap5102_magiatc_kyo_024", None)
