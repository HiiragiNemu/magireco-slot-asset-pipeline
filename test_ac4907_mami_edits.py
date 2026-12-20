import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac4907_mami_edits as audit


class MamiPlanTests(unittest.TestCase):
    def test_selectors_not_numeric(self):
        a, b = audit.SU
        self.assertEqual(audit.role(["ac4907_006", a, b, audit.FINAL]), "SU1_SU2")
        self.assertEqual(audit.role([a, audit.FINAL]), "SU1")
        self.assertEqual(audit.role(["ac4907_002", audit.FINAL]), "NO_416")
        for order in [[b], [b, a], [a, a]]:
            with self.assertRaises(ValueError):
                audit.role(order)

    def test_phrase_boundary_must_match_sound(self):
        wave = np.ones((70*audit.SPF, 2)) * .2
        words = dict(event=audit.SU[0], request="7267", source_sha256="hash",
                     pages=[dict(first=0, end=33, ja="一", zh="一"), dict(first=33, end=70, ja="二", zh="二")])
        with self.assertRaisesRegex(ValueError, "phrase break"):
            audit.trial(words, wave, 6)
        wave[30*audit.SPF:33*audit.SPF] *= .05
        a, b = audit.trial(words, wave, 6)
        self.assertEqual((a["first"], a["end"], b["first"], b["end"]), (6, 39, 39, 76))
        self.assertEqual((a["zh"], b["zh"]), ("巴麻美：一", "二"))
        words["pages"][1]["first"] = 34
        with self.assertRaisesRegex(ValueError, "page span"):
            audit.trial(words, wave, 6)

    def test_unscheduled_result_excluded(self):
        d = dict(request="7269", event=audit.FINAL, source_sha256="s", host_sha256="h", ja="私が、", zh="我",
                 scope="DEFERRED_512_TEXT_ONLY", pages=[dict(ja="私が、", zh="我")])
        v = dict(request="7269", event=audit.FINAL, source_sha256="s", slot="8", bus="VOICE", host="x",
                 nominal="9600")
        label = dict(request="7269", sha256="h", host="x", origin="LABEL_IN_CATALOG", text="", glyphs="0",
                     open_suffix="True", label="24890_mami_AT_私が-", catalog="私が")
        audit.align(d, v, label, None, None)
        with self.assertRaises(ValueError):
            audit.align(dict(d, scope="416_EDIT"), v, label, None, None)
        with self.assertRaises(ValueError):
            audit.align(d, dict(v, slot="9"), label, None, None)
