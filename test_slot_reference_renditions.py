import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_slot_reference_renditions as ref


class StoredReferences(unittest.TestCase):
    def setUp(self):
        self.options = [dict(id=q, width=w, height=h, codecs=c+".profile", url="NOT_FOR_OUTPUT")
                        for q, w, h in ((32, 854, 434), (16, 640, 326)) for c in ("avc1", "hvc1")]
        self.times = [0, 533, 1067, 1333, 1866]
        self.plane = np.zeros((5, 16), np.uint8)
        self.stream = dict(width=854, height=434, time_base="1/16000", codec_name="h264")
        self.data = [(t, "SHA256:"+str(i)*64) for i, t in enumerate([0, 1067, 533, 1333, 1866])]

    def test_metadata_keeps_no_urls_and_refuses_unseen_rung(self):
        self.assertNotIn("NOT_FOR_OUTPUT", json.dumps(ref.ladder(self.options)))
        hd = dict(self.options[0], id=64, width=1280, height=720)
        for rows in [self.options[:-1], self.options+[hd], [hd]+self.options[1:]]:
            with self.assertRaises(ValueError):
                ref.ladder(rows)

    def test_decode_order_preserved_before_sorting_pts(self):
        mux = (self.stream, self.data)
        self.assertEqual(ref.same_mux(mux, mux, (854, 434), 5), self.times)
        for seq in (sorted(self.data), self.data[:-1], [(0, "SHA256:"+"F"*64)]+self.data[1:]):
            with self.assertRaises(ValueError):
                ref.same_mux(mux, (self.stream, seq), (854, 434), 5)

    def test_repeated_pts_wrong_codec_bad_hash_or_different_raster_blocks(self):
        for stream, seq in [(self.stream, [self.data[1]]+self.data[1:]),
                            (dict(self.stream, codec_name="hevc"), self.data),
                            (self.stream, [(0, "SHA256:bad")]+self.data[1:]),
                            (dict(self.stream, width=858), self.data)]:
            mux = (stream, seq)
            with self.assertRaises(ValueError):
                ref.same_mux(mux, mux, (854, 434), 5)

    def test_short_tick_and_unsigned_luma_difference(self):
        other = self.plane.copy()
        other[3] = 255
        q = ref.compare(self.times, self.times, self.plane, other)
        self.assertEqual((q["short_tick_after_frame"], q["worst_frame"], q["worst_luma_abs"]), (2, 3, 255))
        self.assertFalse(q["replacement_approved"] or q["confirmed_hd"])

    def test_clock_changes_must_not_be_hidden_by_frame_index(self):
        with self.assertRaises(ValueError):
            ref.compare(self.times, self.times[:-1]+[1867], self.plane, self.plane)
        for pts in [[0, 533, 1067, 1600, 2133], [0, 533, 1067, 1333, 1599]]:
            with self.assertRaises(ValueError):
                ref.compare(pts, pts, self.plane, self.plane)
        with self.assertRaises(ValueError):
            ref.compare(self.times, self.times, self.plane, self.plane[:-1])

    def test_preflight_no_writes_save_verify_no_overwrite(self):
        with TemporaryDirectory() as td:
            root = Path(td).resolve()
            data = {"SUMMARY.json": b"{}", "SHA256SUMS.txt": b"test"}
            with patch.object(ref, "build", return_value=data), patch("builtins.print"):
                ref.run(root, "preflight")
                self.assertFalse(list(root.iterdir()))
                ref.run(root, "save")
                ref.run(root, "verify")
                file = root/ref.OUT/"SUMMARY.json"
                file.write_bytes(b"other")
                for mode in ("save", "verify"):
                    with self.assertRaises(ValueError):
                        ref.run(root, mode)
                self.assertEqual(file.read_bytes(), b"other")


if __name__ == "__main__":
    unittest.main()
