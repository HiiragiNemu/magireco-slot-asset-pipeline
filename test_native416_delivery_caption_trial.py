import unittest

from tools.frida_runtime_probe import audit_native416_delivery_caption_trial as trial


class DeliveryCaptions(unittest.TestCase):
    def test_round_outward_and_keep_inside(self):
        for bins, frames in [(14, 5), (18, 6), (34, 11)]:
            p = dict(active=bins, end_active=bins, strong=10)
            self.assertEqual(trial.extend(100, 100+frames, p, False), frames)
            with self.assertRaisesRegex(ValueError, "cross cut"):
                trial.extend(100, 99+frames, p, False)

    def test_no_extension_for_delayed_match_or_gap(self):
        p = dict(active=68, strong=43, end_active=76)
        self.assertEqual(trial.extend(2063, 2254, p, True), 0)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            trial.extend(2063, 2254, p, False)

    def test_separate_competing_rows(self):
        for lang in ("zh", "ja"):
            for a, b in ((15, 16), (26, 27), (27, 28)):
                self.assertNotEqual(trial.position(a, lang, "A")["baseline"], trial.position(b, lang, "B")["baseline"])
        for bad in ("A\nB", r"{\i1}A", "", r"A\NB"):
            with self.assertRaises(ValueError):
                trial.position(5, "zh", bad)

    def test_shared_bed_only_once(self):
        parts = [dict(span=n, length=3, output_sample=i*3, source_sample=i) for i, n in enumerate("AB")]
        beds = [dict(event=n, coverage=parts, mode="SHARED_EFFECT_BED", source_sha256="X") for n in "AB"]
        self.assertEqual(list(trial.layer_bed(beds, dict(event="B"), lambda _: "abcd")), [(3, "bcd")])


if __name__ == "__main__":
    unittest.main()
