import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac5101_screen_blend as gl


class CardBlend(unittest.TestCase):
    def setUp(self):
        self.layers = [1]*30
        self.layers[1], self.layers[12] = 3, 7
        self.modes = [0]*23
        self.modes[5] = 16
        self.line = dict(event="e", identity="src", default_skip="False", source="line", role="line",
                         blend="13", renderer="7", opacity="1", default_runs="[[0,13,0]]")
        self.source = dict(source="line", role="line", identity="src", alpha_min="255")

    def test_two_tables_not_direct_gl_blend(self):
        self.assertEqual([gl.route(x, self.layers, self.modes) for x in (0, 2, 13)], [(1, 0), (3, 0), (7, 16)])
        self.modes[5] = 0
        for x in (13, 3, 31, -1):
            with self.assertRaises(ValueError):
                gl.route(x, self.layers, self.modes)

    def test_invalid_table_and_different_shader(self):
        with self.assertRaises(ValueError):
            gl.route(0, [], self.modes)
        with self.assertRaises(ValueError):
            gl.screen_core(b"vec4 GetDestinationColor() { return vec4(0.); }")
        with self.assertRaises(ValueError):
            gl.table(lambda a, n: bytes(n), {})

    def test_only_opaque_lines_on_valid_destination(self):
        row, = gl.layer_schedule([self.line], [self.source], self.layers, self.modes)
        self.assertEqual(row["rgb"], "screen_if_destination_copy_succeeds")
        self.assertFalse(row["runtime_observed"])
        for drift in (dict(renderer="1"), dict(identity=""), dict(source="other"), dict(opacity=".2")):
            with self.assertRaises(ValueError):
                gl.layer_schedule([self.line | drift], [self.source], self.layers, self.modes)
        with self.assertRaises(ValueError):
            gl.layer_schedule([self.line], [self.source | dict(alpha_min="254")], self.layers, self.modes)

    def test_missing_glow_is_not_substituted(self):
        missing = self.line | dict(role="result", identity="", default_skip="True", blend="2", renderer="3")
        self.assertEqual(gl.layer_schedule([missing], [], self.layers, self.modes), [])
        with self.assertRaises(ValueError):
            gl.layer_schedule([missing | dict(role="effect")], [], self.layers, self.modes)

    def test_all_65536_channel_combinations(self):
        x, y = np.indices((256, 256), dtype=np.uint8)
        a, b = np.repeat(x[..., None], 3, axis=-1), np.repeat(y[..., None], 3, axis=-1)
        screen, add = gl.screen(a, b), gl.glow(a, b)
        expected = np.rint((1-(1-x/255)*(1-y/255))*255)
        np.testing.assert_array_equal(screen[..., 1], expected)
        np.testing.assert_array_equal(add[..., 1], np.clip(x.astype(int)+y, 0, 255))
        self.assertEqual((screen[128, 128, 0], add[128, 128, 0]), (192, 255))
        self.assertTrue(np.all(screen <= add))
        np.testing.assert_array_equal(screen, gl.screen(b, a))

    def test_wrong_shapes_and_broadcast(self):
        a = np.zeros((2, 3), np.uint8)
        for fn in (gl.screen, gl.glow):
            for other in (a[:1], a.astype(float), a[:, 1:]):
                with self.assertRaises(ValueError):
                    fn(a, other)
