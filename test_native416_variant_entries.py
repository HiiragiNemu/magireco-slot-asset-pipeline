import unittest

from tools.frida_runtime_probe import audit_native416_variant_entries as audit


class OpeningVariantTests(unittest.TestCase):
    def test_all_ranges_including_breaks(self):
        self.assertEqual(audit.runs([]), [])
        self.assertEqual(audit.runs([True, True, False, True]), [[0, 2], [3, 4]])

    @staticmethod
    def variant(tag):
        frames = [("layer", "pcm", "subtitle")]*20
        frames[1] = (tag, "pcm", "subtitle")
        frames[2] = ("layer", tag, "subtitle")
        frames[3] = ("layer", "pcm", tag)
        return frames, {"x": dict(start=4800, end=14000, sha256="source")}, {"x": (3, 9)}, None

    def test_common_tail_can_start_during_voice(self):
        row = audit.compare(self.variant("a"), self.variant("b"))
        self.assertEqual(row["layer_difference"], [[1, 2]])
        self.assertEqual(row["pcm_difference"], [[2, 3]])
        self.assertEqual(row["text_difference"], [[3, 4]])
        self.assertEqual(row["common_intervals"], [[0, 1], [4, 20]])
        self.assertEqual(row["voices_in_progress"], ["x"])
        self.assertEqual(row["subtitles_in_progress"], ["x"])
        self.assertFalse(row["automatic_cut"])

    def test_disallow_mismatched_voice_provenance(self):
        second = self.variant("b")
        second[1]["x"]["sha256"] = "other"
        with self.assertRaisesRegex(ValueError, "unpaired"):
            audit.compare(self.variant("a"), second)

    def test_reject_entire_duplicate_or_different_length(self):
        a = self.variant("a")
        with self.assertRaises(ValueError):
            audit.compare(a, a)
        second = self.variant("b")
        second[0].pop()
        with self.assertRaisesRegex(ValueError, "mismatched"):
            audit.compare(a, second)

    def test_exclusive_boundary(self):
        voices = {"x": dict(start=1600, end=6400)}
        self.assertEqual(audit.boundary(voices, {"x": (1, 4)}, 4), ([], []))
        self.assertEqual(audit.boundary(voices, {"x": (1, 4)}, 1), ([], []))
        self.assertEqual(audit.boundary(voices, {"x": (1, 4)}, 2), (["x"], ["x"]))
