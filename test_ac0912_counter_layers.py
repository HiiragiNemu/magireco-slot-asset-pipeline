"""Exercise local layout rules independently from media."""
import unittest
from tools.frida_runtime_probe import audit_ac0912_counter_layers as m


class CounterLayers(unittest.TestCase):
    def test_used_decimal_places(self):
        for length in range(1, 5):
            xy = [m.position(i, length) for i in range(1, 5)]
            self.assertEqual([y for _, y in xy], [65]*length+[30065]*(4-length))
            self.assertEqual([x-xy[i+1][0] for i, (x, _) in enumerate(xy[:length-1])], [260]*(length-1))
        self.assertEqual(m.position(4, 4), (-470, 65))
        self.assertEqual(m.position(4, 3), (-210, 30065))

    def test_plus_is_not_centered_like_digit(self):
        self.assertEqual([m.position(5, d) for d in range(1, 5)],
                         [(-155, 110), (-285, 110), (-415, 110), (-675, 110)])
        self.assertEqual(m.position(0, 4), (520, 110))
        for args in [(6, 4), (0, 5), (1, 0)]:
            with self.assertRaises(ValueError):
                m.position(*args)

    def test_wrong_track_count(self):
        with self.assertRaisesRegex(ValueError, "track count"):
            m.sample_block(bytes(64), 0, 4)

    def test_no_big_or_loop_phase_substitution(self):
        with self.assertRaisesRegex(ValueError, "layer identity"):
            m.check_layer({}, "00_big", 0)
        name = m.PREFIX+"G.dgm"
        z = dict(movie_resource=dict(movie_name=name), movie_media_reference=name, authored_layer_reference=name)
        with self.assertRaisesRegex(ValueError, "wrong movie"):
            m.check_layer(z, "G", 1)
