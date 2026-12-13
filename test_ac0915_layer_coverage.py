import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac0915_layer_coverage as film


def host(offset=0, count=149, length=260, loop=100, flags="[0, 3, 1]"):
    return dict(start=offset, frames=count, cut_offset=0, cut_frames=length, flags=flags, loop=loop,
                fields=str([offset, offset+count-1]*3+[-1]))


def plane(i, a, b):
    return dict(source=dict(global_index=i), event_start_frame=a, event_end_frame_inclusive=b-1,
                parent_z2d="x", effective_renderer_state=1, virtual_layer_rect_ltrb=list(film.bg.CROP))


class IslandAudit(unittest.TestCase):
    def test_149_to_260_is_not_hold_or_full_restart(self):
        ticks, start = film.local_span(host(), 260)
        self.assertEqual(start, 0)
        self.assertEqual(ticks, list(range(149)) + [100+i % 49 for i in range(111)])
        self.assertEqual(ticks[-1], 112)

    def test_no_carry_assumption_past_cut(self):
        ticks, _ = film.local_span(host(length=149), 153)
        self.assertEqual(ticks[-5:], [148, None, None, None, None])

    def test_early_stop_and_late_base_are_distinct(self):
        face = host(count=30, length=498, loop=0, flags="[0, 2, 0]")
        plate = host(offset=18, count=480, length=498, loop=0, flags="[0, 2, 1]")
        self.assertEqual(film.local_span(face, 498)[0], list(range(30))+[None]*468)
        self.assertEqual(film.local_span(plate, 498)[0], [None]*18+list(range(480)))

    def test_one_layer_per_host_does_not_allow_a_hole_or_overlap(self):
        raw = {1: list(range(100)), 2: list(range(50))}
        def schedule(a):
            return film.schedule({"presentation_frame_count": 260,
                                  film.bc.VISIBLE: [plane(1, 0, 100), plane(2, a, 149)]}, {"x": host()}, raw)
        frames, used = schedule(100)
        self.assertEqual(frames[149][0][:2], (2, 0))
        self.assertEqual(len(used[2]), 49)
        for t in (99, 101):
            with self.assertRaises(ValueError):
                schedule(t)

    def test_tail_must_be_contiguous_and_actually_addressed(self):
        raw = {7: "ABCD", 8: "ZCD", 9: "ACBD"}
        used = {7: {0, 1}, 8: {0, 1, 2}, 9: set(range(4))}
        self.assertEqual(film.tail_matches(raw, used, 7), [(8, 1)])
        used[8].remove(2)
        self.assertEqual(film.tail_matches(raw, used, 7), [])
        used[7] = {0, 2}
        with self.assertRaises(ValueError):
            film.tail_matches(raw, used, 7)

    def test_no_cross_gap_match_or_overlapping_self_savings(self):
        self.assertEqual(list(film.partial_runs("abc", "dabcd")), [(0, 1, 3)])
        self.assertEqual(list(film.partial_runs(["x", None, "y"], ["x", None, "y"])), [(0, 0, 1), (2, 2, 1)])
        rows = [dict(event="x", catalogue_av="x", audio_text_sha="audio")]
        self.assertEqual(film.overlap_ledger(rows, {"x": ["same"]*20}, [], {}), [])

    def test_crop_blend_layer_order_and_pair_hash_not_asset_name(self):
        raw = {1: ["xy"], 2: ["xy"], 3: ["xz"]}
        base = (1, 0, 1, (0, 0, 8, 8))
        keys = lambda *layers: film.stack_keys([layers], raw)
        self.assertEqual(keys(base), keys((2, *base[1:])))
        for change in ((3, *base[1:]), (1, 0, 3, base[3]), (1, 0, 1, (1, 0, 8, 8))):
            self.assertNotEqual(keys(base), keys(change))
            self.assertNotEqual(keys(base, change), keys(change, base))

    def test_mask_observes_base_not_bright_border(self):
        y = np.full((200, 2, 2), 200, np.uint8)
        y[90:, 1] = 16
        holes = np.zeros_like(y, bool)
        holes[:, 1] = True
        self.assertEqual(film.dark_suffix(film.measure_luma(y, holes)), 150)
        holes[12] = False
        with self.assertRaises(ValueError):
            film.measure_luma(y, holes)

    def test_no_diagnosis_on_black_opening_flash_or_interrupted_loss(self):
        for data in ([16]*200, [120]*199, [120]*50+[16]*100+[120]*50, [120]*88+[np.nan]+[16]*111,
                     [120]*90+[16]*20+[120]+[16]*89):
            with self.assertRaises(ValueError):
                film.dark_suffix(np.array(data))
