import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import repair_native416_patch_fidelity as edit


class PatchFidelityTests(unittest.TestCase):
    @staticmethod
    def media(*levels):
        return np.repeat(np.array(levels, dtype="u1")[:, None], edit.legacy.Y*3//2, axis=1)

    def test_identity_reuse_gap_and_end(self):
        x = dict(start=0, end=3, frames=3, identity="1")
        y = dict(start=3, end=7, frames=4, identity="2")
        edit.layout([x, y], 7)
        for bad in (dict(y, start=2), dict(y, identity="1"), dict(y, end=6)):
            with self.assertRaises(ValueError):
                edit.layout([x, bad], 7)
        with self.assertRaises(ValueError):
            edit.layout([x, y], 8)

    def test_offset_and_collapse_are_separate(self):
        a = self.media(0, 250, 249, 100)
        b = self.media(0, 250, 250, 100)
        r = edit.compare(a, b)
        self.assertEqual([r[k] for k in ("visible", "ambiguous", "collapsed", "max_collapsed_step")],
                         [2, 0, 1, 1])
        # Reversing the entire sequence can be closer to the correct neighbor by chance.
        swapped = edit.compare(a, a[[1, 0, 3, 2]])
        self.assertEqual((swapped["ambiguous"], swapped["positions"]), (2, "1,3"))

    def test_chroma_difference_is_counted(self):
        x = self.media(220, 220)
        y = x.copy()
        y[0, edit.legacy.Y:] = 0
        result = edit.compare(y, x)
        self.assertGreater(result["yuv_mean"], 0)
        self.assertEqual((result["collapsed"], result["mean"]), (1, 0))

    def test_one_bad_section_blocks(self):
        row = dict(new_mean=1, old_mean=2, new_peak=1, old_peak=2, new_ambiguous=0, new_visible=5,
                   old_visible=5, new_yuv_mean=1, old_yuv_mean=2, new_max_collapsed_step=0)
        edit.verify_quality([row])
        for bad in (dict(new_peak=2), dict(new_mean=3), dict(new_yuv_mean=3), dict(new_ambiguous=1),
                    dict(new_visible=4), dict(new_max_collapsed_step=0.15)):
            with self.assertRaises(ValueError):
                edit.verify_quality([row, dict(row, **bad)])

    def test_audio_requires_exact_stream_and_decoded_silence(self):
        with patch.object(edit.legacy.dual, "probe", return_value={"aac": "digest"}), \
             patch.object(edit.legacy.br.clock, "audio", return_value=np.zeros((1600, 2))) as pcm:
            edit.verify_video(None, 1, "digest")
            with self.assertRaises(ValueError):
                edit.verify_video(None, 1, "other")
            pcm.return_value[1599, 1] = 1e-10
            with self.assertRaises(ValueError):
                edit.verify_video(None, 1, "digest")


if __name__ == "__main__":
    unittest.main()
