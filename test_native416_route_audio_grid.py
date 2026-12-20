import unittest

from tools.frida_runtime_probe import audit_native416_route_audio_grid as q


class TestRouteGrid(unittest.TestCase):
    def test_rounding_before_limiter(self):
        for frame, ms, lag in [(0, 0, 239), (5, 167, 255), (6, 200, 239), (40, 1333, 223)]:
            grid, start = q.placement(frame, ms)
            self.assertEqual((grid, start-grid), (frame*1600, lag))
            self.assertEqual(q.placement(frame), (grid, grid))
        for bad in [(-1, None), (6.25, 200), (5, 166)]:
            with self.assertRaises(ValueError):
                q.placement(*bad)

    def test_session_time_is_not_an_override(self):
        left = dict(request=766, session="a", start_ms=1000)
        right = dict(request=3501, session="a", start_ms=1231)
        mix = {766: 486639, 3501: 496239}
        row = q.crosscheck(left, right, "test", mix)
        self.assertEqual((row["entry_delta_ms"], row["edition_delta_samples"]), (231, 9600))
        self.assertFalse(row["rebase"])
        for bad in (dict(session="b"), dict(start_ms=1000)):
            with self.assertRaises(ValueError):
                q.crosscheck(left, dict(right, **bad), "test", mix)
