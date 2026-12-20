import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_news_route_clocks as audit


class NewsRouteClocks(unittest.TestCase):
    def test_parent_not_rounded_ms(self):
        z = dict(volume_bus="VOICE", strict_no_bgm_disposition="RETAIN_VERIFIED_VOICE", z2d_name="qb",
                 start_ms=33, event_global_start_frame=1, event_global_start_resolved=True,
                 timing_scope="event_global_exact_parent_scene_and_child_callback",
                 timing_evidence="runtime_parent_scene_z2d_start_plus_exact_child_callback_frame_0")
        h = {"qb": dict(start="1")}
        self.assertEqual(audit.source_clock(z, h), 1600)
        for k, v in (("event_global_start_resolved", False), ("timing_scope", "child"),
                     ("event_global_start_frame", 0), ("volume_bus", "BGM")):
            with self.assertRaises(ValueError):
                audit.source_clock(z | {k: v}, h)

    def test_audio_component_keeps_milliseconds(self):
        s = dict(volume_bus="SE", strict_no_bgm_disposition="RETAIN_VERIFIED_SE", start_ms=680,
                 timing_evidence="official_event_audio_component_event_global_start")
        self.assertEqual(audit.source_clock(s, {}), 32640)

    def test_native_successor_not_alias(self):
        row = dict(row="32", selectors="1|4|6", native="A|B|"+audit.DEFER, retained="A|B", terminal_deferred="True")
        nodes = list(audit.route(row, {"B": "C"}, {"A", "B"}))
        self.assertEqual([x["mode"] for x in nodes], ["BODY", "EMBEDDED"])
        self.assertEqual([x["successor"] for x in nodes], ["B", audit.DEFER])
        self.assertEqual(nodes[0]["projection"], "A|"+audit.INTRO+"|C")
        for seq in ("A|B|B", "A|"+audit.DEFER+"|B", "A|D"):
            with self.assertRaises(ValueError):
                list(audit.route(row | dict(native=seq), {"B": "C"}, {"A", "B"}))

    def test_signal_distinct_from_sample_count(self):
        x = np.zeros((3000, 2), dtype="f4")
        self.assertEqual(audit.extent(x, len(x))["kind"], "INSIDE")
        self.assertEqual(audit.extent(x, 500)["kind"], "ZERO")
        x[2000, 1] = 1e-6
        self.assertEqual(audit.extent(x, 500)["kind"], "NONZERO")
        x[2000:, 1] = .25
        self.assertEqual(audit.extent(x, 500)["kind"], "ACTIVE")
        with self.assertRaises(ValueError):
            audit.extent(x, 0)

    def test_keyed_by_event_and_request(self):
        a = dict(event="A", request="8310")
        b = a | dict(event="B")
        self.assertEqual(len(audit.entries([a, b])), 2)
        with self.assertRaises(ValueError):
            audit.entries([a, a])


if __name__ == "__main__":
    unittest.main()
