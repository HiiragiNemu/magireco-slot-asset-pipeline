import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_button_background as bg


class ButtonBackgroundTests(unittest.TestCase):
    def test_opaque_rectangle_can_hide_a_transparent_picture(self):
        plate = np.full((2, 288, 512), 255, dtype=np.uint8)
        with self.assertRaises(ValueError):
            bg.masks(plate, (0, 0, 1280, 720))
        plate[:, 70:100, 80:120] = 0
        m = bg.masks(plate, (0, 0, 1280, 720))
        self.assertEqual(m["min_low_inside_raw"], 1200)
        self.assertGreater(m["min_low_projected"], 0)

    def test_project_affine_and_padding(self):
        full = np.full((288, 512), 255, dtype=np.uint8)
        cropped = bg.project(full, (0, 107, 1280, 827))
        self.assertFalse(cropped[:43].any())
        self.assertTrue((cropped[43:] == 255).all())
        ramp = np.repeat((np.arange(512)//2).astype(np.uint8)[None], 288, axis=0)
        col = bg.project(ramp, (0, 0, 1280, 720))[0]
        self.assertTrue(24 <= col[0] <= 26 and 229 <= col[-1] <= 231)
        with self.assertRaises(ValueError):
            bg.project(ramp, (-1, 0, 1280, 720))

    def test_layer_hash_pair_including_empty_roots(self):
        layer = dict(hash_low=17, hash_high=31, index=0)
        node = dict(layer, type=38, child_count=1, children=[dict(children=[], child_count=0)])
        cut = dict(cut_name="b", instance_offset_frames=0, cut_start_frame=0,
                   cut_end_frame=99, nodes=[node], node_count=1, cut_end_frame_inclusive=99)
        scene = dict(index=0, parallel_scene_order=0, cuts=[cut], name="b", cut_count=1,
                     type2_presentation_frame_count=100, event_global_start_frame=0)
        snapshot = dict(arch="arm64", layer_count=1, layers=[layer], scene_count=1, scenes=[scene])
        event = dict(event_id="test", scenes=[scene])
        rows = bg.roots(event, snapshot, {(17, 31): 0})
        self.assertEqual((rows[0]["layer"], rows[0]["children"]), (0, []))
        node["type"] = 20
        with self.assertRaises(ValueError):
            bg.roots(event, snapshot, {(17, 31): 0})
        with self.assertRaises(ValueError):
            bg.layer_map([dict(index=i, hash_words=[0, 1]) for i in range(105)])

    def test_entry_and_later_button_are_not_interchangeable(self):
        plate = dict(layer=47, children=["cb.z2d"], end_exclusive=84)
        empty = dict(layer=5, children=[])
        active = dict(layer=5, children=["back"])
        events = {"prev": [active], "entry": [plate, empty], "cb": [plate], "after": [active, plate]}
        rows = {0: [(0, "entry"), (2, "after")], 1: [(0, "prev"), (1, "cb"), (2, "after")]}
        sel = {k: [dict(parent_z2d="cb", event_end_frame_inclusive=83)] for k in ("cb", "entry")}
        pos = [dict(unit=k, route=j, position=j, original=k) for j, k in enumerate(("entry", "cb"))]
        results = bg.classify(rows, events, sel, pos, 28)
        self.assertTrue(results[0]["disposition"].startswith("ENTRY_REPLACES"))
        self.assertTrue(results[1]["disposition"].startswith("PRIOR_LAYER"))
        self.assertFalse(any(x["playback_verified"] for x in results))
        for bad in [pos[:1], pos+pos[:1]]:
            with self.assertRaises(ValueError):
                bg.classify(rows, events, sel, bad, 28)
        events["cb"].append(empty)
        with self.assertRaises(ValueError):
            bg.classify(rows, events, sel, pos, 28)
