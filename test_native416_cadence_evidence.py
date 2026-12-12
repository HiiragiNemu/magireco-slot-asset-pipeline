import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_overlay_cadence as cadence
from tools.frida_runtime_probe import audit_native416_overlay_readback as readback
from tools.frida_runtime_probe import audit_native416_unequal_spans as spans


class EvidenceTests(unittest.TestCase):
    def test_same_name_is_not_a_movie_identifier(self):
        layer = dict(element="0x70000001", source="clip", first=126, end=149, layout_frames=23,
                     source_frames=5, cut_frames=260, status="STRUCTURAL_KEY")
        parent = dict(start=5, frames=144, loop=121, status="STRUCTURAL_KEY")
        rec = dict(movie_element_id=0x70000001, start_frame=121, end_frame_inclusive=143,
                   movie_name="clip.dgm", time_remap_frame=0x7ffffff, movie_flag=0)
        other = dict(rec, movie_element_id=0x70000000, start_frame=0)
        result = spans.movie_span(layer, parent, [other, rec])
        self.assertEqual((result["requested"], result["source_only"], result["past_eof"]), (23, 0, 18))
        for records in ([rec, rec], [other], [dict(rec, time_remap_frame=0)], [dict(rec, movie_flag=1)],
                        [dict(rec, end_frame_inclusive=142)], [dict(rec, movie_name="alias.dgm")]):
            with self.subTest(records=records), self.assertRaises(ValueError):
                spans.movie_span(layer, parent, records)
        longer = spans.movie_span(dict(layer, source_frames=33, cut_frames=100), parent, [rec])
        self.assertEqual((longer["source_only"], longer["past_eof"], longer["exceeds_parent"]), (10, 0, True))

    def test_raw_changes_not_frame_losses(self):
        x = np.zeros((5, 4), dtype=np.uint8)
        y = x.copy()
        y[2, 3] = 1
        row, = cadence.compare("e", 100, x, y)
        self.assertEqual((row["frame"], row["global_frame"]), (2, 102))
        self.assertNotEqual(row["revised_sha256"], row["old_sha256"])
        with self.assertRaises(ValueError):
            cadence.compare("e", 100, x[:-1], y)

    def test_counter_rejects_eof_leak_and_changed_input(self):
        old = [n if n % 3 else n-1 for n in range(1, 201)]
        marker = dict(corrected=[0]*60+list(range(1, 201))+[0], previous=[0]*60+old+[200], wrong_in_span=66)
        readback.verify_counter(marker)
        for alt in (dict(marker, corrected=marker["corrected"][:-1]+[200]), dict(marker, wrong_in_span=0)):
            with self.assertRaises(ValueError):
                readback.verify_counter(alt)


if __name__ == "__main__":
    unittest.main()
