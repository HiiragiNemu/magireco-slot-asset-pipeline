import struct
import unittest

from tools.frida_runtime_probe import audit_native416_challenge_projection as view


class ViewportTests(unittest.TestCase):
    def test_two_different_virtual_layers_have_same_origin(self):
        background = view.viewport_origin([128, 0, 1024, 576], [0, 0])
        actor = view.viewport_origin([0, 0, 1280, 1024], [0, -224])
        self.assertEqual(background, ([0, -224], [512, 288], [128, 0]))
        self.assertEqual(actor, ([0, -224], [640, 288], [128, 0]))
        self.assertEqual(view.viewport_origin([0, 0, 1280, 1024], [0, 0])[2], [128, 224])

    def test_odd_viewport_uses_integer_halves(self):
        matrix, local, origin = view.viewport_origin([2, 3, 101, 91], [0, 0], (200, 200), (100, 90))
        self.assertEqual((matrix, local, origin), ([-48, -52], [50, 45], [2, 3]))

    def test_rejects_invalid_or_fractional_view(self):
        for rect in ([0, 0, 1280, 1025], [0, 1, -1, 10], [0.25, 0, 24, 24]):
            with self.assertRaises(ValueError):
                view.viewport_origin(rect, [0, 0])

    def test_title_is_scaled_inside_the_existing_native_picture(self):
        base = dict(position=[512, 288], pivot=[512, 288], scale=[1, 1], rotation=0, layer_width=1024,
                    layer_height=576, final_scale=1, scale_z=1, position_z=0, pivot_z=0)
        self.assertEqual(view.rectangle(base, [128, 0])[1], [0, 0, 416, 232])
        title = dict(base, scale=[0.800000011920929]*2)
        self.assertEqual(view.rectangle(title, [128, 0])[1], [42, 23, 333, 186])
        for change in (dict(scale=[0.8, 0.8]), dict(pivot=[0, 0]), dict(rotation=90)):
            with self.assertRaises(ValueError):
                view.rectangle(dict(base, **change), [128, 0])
        with self.assertRaises(ValueError):
            view.rectangle(base, [128, -224])

    def test_container_requires_clean_parent_and_ordered_children(self):
        data = struct.pack("<I4s2I9i", 8, b"\x02a\0\0", 123, 456, -1, -1, 0, 0, 0, 256, 1, 0, 0)
        self.assertEqual(view.container(view.nodes.Reader(data, 0), 8), ("a", (123, 456), 1))
        for pos in (0, 16, len(data)-8):
            broken = bytearray(data)
            broken[pos] ^= 1
            with self.assertRaises(ValueError):
                view.container(view.nodes.Reader(broken, 0), 8)


if __name__ == "__main__":
    unittest.main()
