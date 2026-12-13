import unittest

import numpy as np

from tools.frida_runtime_probe import repair_ac0915_editorial_control as control


def layer(idx, frame=0, blend=1):
    return idx, frame, blend, control.bg.CROP


class EditorialControlTests(unittest.TestCase):
    def test_exact_first_pass_transition_and_independent_overlay(self):
        for t, k, j, fk, fj in [(0, 2298, 0, 7007, 0), (60, 2298, 60, 7008, 0),
                                (100, 2299, 0, 7008, 40), (148, 2299, 48, 7008, 88),
                                (149, 2299, 0, 7008, 89), (198, 2299, 0, 7008, 138),
                                (259, 2299, 12, 7008, 199)]:
            control.check_premium(t, [layer(k, j), layer(fk, fj)])
        for pair in ([layer(2299, 48), layer(7008, 89)], [layer(2299, 0), layer(7008, 0)]):
            with self.assertRaises(ValueError):
                control.check_premium(149, pair)

    def test_isolated_layer_does_not_clone_previous(self):
        rgb = np.full((1, 2, 3, 3), 238, np.uint8)
        alpha = np.zeros((1, 2, 3), np.uint8)
        assets = {1: (rgb, alpha)}
        self.assertIsNone(control.compose([], assets))
        self.assertFalse(control.compose([layer(1)], assets).any())
        with self.assertRaises(ValueError):
            control.compose([layer(1, -1)], assets)

    def test_source_over_respects_order_and_alpha(self):
        a = np.array([[[0, 128, 255]]], np.uint8)
        white = np.full((1, 1, 3, 3), 255, np.uint8)
        assets = {1: (white, np.full_like(a, 255)), 2: (np.zeros_like(white), a)}
        got = control.compose([layer(1), layer(2)], assets)
        self.assertEqual(got[0, :, 0].tolist(), [255, 127, 0])
        self.assertTrue((control.compose([layer(2), layer(1)], assets) == 255).all())

    def test_saturated_add_only_for_the_verified_pair(self):
        rgb = np.full((1, 1, 1, 3), 209, np.uint8)
        alpha = np.full((1, 1, 1), 255, np.uint8)
        assets = {k: (rgb, alpha) for k in (7150, 7154, 7155)}
        self.assertEqual(control.compose([layer(7150), layer(7154, blend=3)], assets).min(), 255)
        with self.assertRaises(ValueError):
            control.compose([layer(7154, blend=3)], assets)
        alpha.fill(200)
        with self.assertRaises(ValueError):
            control.compose([layer(7150), layer(7155, blend=3)], assets)

    def test_opaque_underlay_at_native_size_and_malformed_alpha(self):
        rgb = np.zeros((1, 232, 416, 3), np.uint8)
        a = np.ones(rgb.shape[:-1], np.uint8)
        self.assertIs(control.project(rgb, a, control.bg.CROP)[0], rgb)
        with self.assertRaises(ValueError):
            control.project(rgb, a[:, :1], control.bg.CROP)

    def test_failing_one_late_frame_vetoes_the_control(self):
        values = np.full((200, 232, 416), 134, np.uint8)
        holes = np.ones_like(values, bool)
        values[:89] = 16
        self.assertEqual(control.restored(values, holes)["low"], 134)
        values[-1] = 16
        with self.assertRaises(ValueError):
            control.restored(values, holes)
