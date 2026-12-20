import unittest

from tools.frida_runtime_probe import audit_native416_ranch_conservation as edit


class Conservation(unittest.TestCase):
    def setUp(self):
        self.row = dict(old="0", picture_from="1", new="0", event="ac1102_005",
                        frame="176", target="ac1102_008", title_phrase_reassigned="False")
        self.key = ("frame", "pcm", ("ja", "zh"))

    def test_exact_donor_required_in_all_domains(self):
        k = self.key
        self.assertFalse(edit.compare([k, k], [k], self.row))
        for changed in [("other", k[1], k[2]), (k[0], "quiet", k[2]), (k[0], k[1], ("ja", "diff"))]:
            with self.assertRaises(ValueError):
                edit.compare([k, changed], [k], self.row)
            with self.assertRaises(ValueError):
                edit.compare([k, k], [changed], self.row)

    def test_explicit_audio_and_both_caption_moves(self):
        row = dict(self.row, event="ac1102_001", target="ac1102_001", frame="69",
                   picture_from="0", title_phrase_reassigned="True")
        target = ("frame", "changed", ("", ""))
        self.assertTrue(edit.compare([self.key], [target], row))
        for key in ("68", "80"):
            with self.assertRaises(ValueError):
                edit.compare([self.key], [target], dict(row, frame=key))
        with self.assertRaises(ValueError):
            edit.compare([self.key], [("frame", "changed", ("", "zh"))], row)
        with self.assertRaises(ValueError):
            edit.compare([self.key], [self.key], row)

    def test_mapping_bounds_and_missing_columns(self):
        with self.assertRaises(ValueError):
            edit.compare([self.key]*2, [self.key], dict(self.row, new="-1"))
        with self.assertRaises(ValueError):
            edit.compare_rows([{"frame": "4"}], [{"frame": 4, "end": 7}])
