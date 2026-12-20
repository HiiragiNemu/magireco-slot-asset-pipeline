import json
import unittest

from tools.frida_runtime_probe import audit_ac5102_picture_clocks as pc


def host(start, n, loop, duration, repeat=True):
    return dict(start=str(start), frames=str(n), loop=str(loop), cut_frames=str(duration),
                flags=json.dumps([0, 3 if loop else 2, int(repeat)]),
                fields=json.dumps([start, start+n-1]*3+[-1]))


def layer(key, order, left, right):
    return dict(role="NATIVE_BODY", order=str(order), source=key, runs=json.dumps([[left, right, 0]]))


class TestPictureClocks(unittest.TestCase):
    def test_246_short_loop_not_intro_or_hold(self):
        clock = pc.conditional(host(0, 231, 211, 260))
        self.assertEqual(pc.runs(clock, 0, 91), [[0, 91, 0]])
        self.assertEqual(pc.runs(clock, 91, 211), [[91, 211, 0]])
        self.assertEqual(pc.runs(clock, 211, 231), [[211, 231, 0], [231, 251, 0], [251, 260, 0]])

    def test_button_extra_cycles_clipped_to_parent(self):
        for start, duration, tail in [(165, 351, 6), (7, 186, 47)]:
            clock = pc.conditional(host(start, 84, 36, duration))
            self.assertEqual(pc.runs(clock, 0, 36), [[start, start+36, 0]])
            spans = pc.runs(clock, 36, 84)
            self.assertEqual(spans[-1], [duration-tail, duration, 0])
            self.assertEqual(sum(b-a for a, b, _ in spans), duration-start-36)

    def test_finite_key_does_not_repeat(self):
        clock = pc.conditional(host(0, 18, 12, 39, repeat=False))
        self.assertEqual(clock, list(range(18))+[None]*21)
        self.assertEqual(pc.runs(clock, 12, 18), [[12, 18, 0]])
        self.assertEqual(pc.runs(pc.conditional(host(0, 120, 0, 210)), 0, 120), [[0, 120, 0], [120, 210, 0]])

    def test_reject_drift_and_missing_frames(self):
        with self.assertRaises(ValueError):
            pc.conditional(host(0, 18, 12, 39) | {"fields": "[0,17,0,17,0,18,-1]"})
        with self.assertRaises(ValueError):
            pc.frames(0, 18, 18, 39, True)
        for layers in ([layer("x", 0, 1, 4)], [layer("x", 0, 0, 4), layer("x", 0, 1, 3)]):
            with self.assertRaisesRegex(ValueError, "body gap"):
                pc.body_paths("test", 4, layers)

    def test_order_is_a_sensitivity_not_a_verdict(self):
        plans = [layer("a", 0, 0, 3), layer("b", 1, 1, 4)]
        path = pc.body_paths("test", 4, reversed(plans))
        self.assertEqual(path[1], [(0, "a", 1), (1, "b", 0)])
        result, = pc.traversal({"test": path}, {"a": ["x", "y", "z"], "b": ["y", "q", "r"]})
        self.assertEqual((result["ticks"], result["different_yuv_alpha"]), (2, 1))
        self.assertFalse(result["resolved_order"])

    def test_screen_reference_black(self):
        pc.blend_probes()


if __name__ == "__main__":
    unittest.main()
