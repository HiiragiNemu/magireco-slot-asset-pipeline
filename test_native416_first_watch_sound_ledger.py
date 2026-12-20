import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_native416_first_watch_sound_ledger as ar


class SoundLedger(unittest.TestCase):
    def test_import_preserves_signed_zero_and_adjacent_mixes(self):
        source = np.array([[-0., 0.], [0., -0.]], "<f4")
        layer = np.ones_like(source)*.25
        out = ar.assemble(4, .5, [(2, source, True), (0, layer, False), (0, layer, False)])
        self.assertEqual(out[2:].tobytes(), source.tobytes())
        np.testing.assert_array_equal(out[:2], layer)

    def test_no_import_overlap_in_either_order(self):
        layer = np.zeros((2, 2), "<f4")
        for a, b in ((True, False), (False, True), (True, True)):
            with self.assertRaisesRegex(ValueError, "overlapping"):
                ar.assemble(3, 1, [(1, layer, a), (0, layer, b)])

    def test_padding_and_silent_samples(self):
        for count in (1600, 2623):
            with patch.object(ar.clock, "audio", return_value=np.zeros((count, 2))):
                self.assertEqual(ar.silent(None, 1600).shape, (1600, 2))
        for data in (np.zeros((1599, 2)), np.zeros((2624, 2)), np.ones((1600, 2))*1e-12):
            with patch.object(ar.clock, "audio", return_value=data):
                with self.assertRaises(ValueError):
                    ar.silent(None, 1600)

    def test_reject_song_or_wrong_split(self):
        cue = dict(sid=551, bus="BGM", included=False)
        q = dict(device_sample_proven=False, gain=.55, common_split_sample=192000, cues=[cue]*9)
        with self.assertRaisesRegex(ValueError, "excluded BGM"):
            ar.countdown(q, None, {}, 619*1600)
        q["common_split_sample"] += 1
        with self.assertRaisesRegex(ValueError, "countdown contract"):
            ar.countdown(q, None, {}, 619*1600)

    def test_reject_incomplete_route(self):
        doc = dict(strict_no_bgm=True, publication_approved=False, bilibili_uploaded=False,
                   source_media_modified=False, mix=dict(cues=[]))
        with self.assertRaisesRegex(ValueError, "route imports"):
            ar.route(None, {}, 22, doc, 0, None, {})

    def test_no_spill_before_import(self):
        cue = dict(chapter=1, destination_sample=0, source=dict(path="a.mp4", sha256="x"),
                   samples=1601, basis="verified_no_bgm_route_pcm")
        doc = dict(strict_no_bgm=True, publication_approved=False, bilibili_uploaded=False,
                   source_media_modified=False, mix=dict(cues=[cue]),
                   chapters=[dict(start_frame=0, end_frame_exclusive=1)])
        with self.assertRaisesRegex(ValueError, "crosses chapter"):
            ar.route(None, {}, 22, doc, 1600, None, {})


if __name__ == "__main__":
    unittest.main()
