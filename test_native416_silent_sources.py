import unittest
import numpy as np

from tools.frida_runtime_probe import audit_native416_silent_sources as mod


class SilentFamilyTests(unittest.TestCase):
    @staticmethod
    def media(*values):
        return np.repeat(np.asarray(values, dtype=np.uint8)[:, None], mod.legacy.Y * 3 // 2, axis=1)

    @staticmethod
    def parts(lengths, cut):
        total = sum(n for n, _ in lengths)
        host = dict(role="primary", status="STRUCTURAL_KEY", host="test", event="e", layers=str(len(lengths)),
                    fields=str([0, total-1]*3+[-1]), frames=str(total), cut_frames=str(cut),
                    flags="[0, 2, 1]", calls="0", start="0", cut_offset="0", loop="0")
        end, layers = 0, []
        for n, size in lengths:
            layers.append(dict(host="test", event="e", source="source", authored="source",
                               first=str(end), end=str(end+n), source_frames=str(size), layout_frames=str(n),
                               width="416", height="232", opacity="1.0", blend="0"))
            end += n
        return host, layers

    def test_parent_cut_is_not_archive_length(self):
        args = self.parts([(4, 4), (3, 3)], 6)
        self.assertEqual(mod.bounded(18, *args, 6), [4, 2])
        with self.assertRaises(ValueError):
            mod.bounded(18, *args, 7)
        with self.assertRaises(ValueError):
            mod.bounded(16, *args, 6)

    def test_material_covers_both_unscheduled_tails(self):
        args = self.parts([(5, 7), (8, 9)], 4)
        self.assertEqual(mod.bounded(34, *args, 16), [7, 9])
        with self.assertRaises(ValueError):
            mod.bounded(34, *args, 13)

    def test_order_and_overlays_fail_closed(self):
        for edit in (dict(first="3"), dict(opacity="0.5"), dict(blend="2"), dict(source="other")):
            host, layers = self.parts([(4, 4), (5, 5)], 9)
            layers[-1].update(edit)
            with self.assertRaises(ValueError):
                mod.bounded(16, host, layers, 9)

    def test_extension_must_keep_existing_pixels_and_match_both_ordinals(self):
        src = self.media(90, 120, 150)
        candidate = self.media(90, 119, 151)
        self.assertEqual(mod.extension(candidate[:2], candidate, src[-2:]), [1, 31, 31, 1])
        with self.assertRaises(ValueError):
            mod.extension(src[:2], candidate, src[-2:])
        with self.assertRaises(ValueError):
            mod.extension(src[:2], self.media(90, 120, 120), src[-2:])

    def test_collapse_does_not_count_native_hold(self):
        x = self.media(220, 220, 221, 223, 2)
        y = self.media(220, 220, 220, 223, 2)
        stats = mod.comparisons(x, y, y)
        self.assertEqual([stats[k] for k in ("edges", "weak", "source_equal", "current_collapsed", "ambiguous")],
                         [2, 2, 1, 1, 0])
        self.assertEqual(stats["collapsed_at"], "[2]")
        self.assertEqual(stats["max_collapsed_step"], 1)

    def test_shifted_and_tied_motion_are_ambiguous(self):
        x = self.media(255, 3)
        for y in (self.media(255, 255), self.media(129, 129)):
            self.assertEqual(mod.comparisons(x, x, y)["ambiguous"], 1)
        with self.assertRaises(ValueError):
            mod.comparisons(x, x, x[:1])


if __name__ == "__main__":
    unittest.main()
