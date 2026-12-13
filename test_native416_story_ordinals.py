import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_native416_story_ordinals as audit


class PrimaryOrdinals(unittest.TestCase):
    def test_lost_weak_transition_is_not_playback_order(self):
        a = np.zeros((4, audit.legacy.Y*3//2), dtype=np.uint8)
        a[1:, 0] = 1
        a[3, :] = 90
        b = a.copy()
        b[1, 0] = 0
        row = dict(group=8, event="e", identity="id", start=55, end=59)
        calc = audit.measure(row, a, b, "none")
        self.assertEqual((calc["lost_global"], calc["collapsed"], calc["ambiguous"]), ("56", 1, 0))
        with self.assertRaises(ValueError):
            audit.lost(a, b[:-1], 0)

    def test_hold_is_separate_from_source_frames(self):
        a = np.array([[0], [3]], dtype="u1")
        row = dict(end=2, hold=2)
        self.assertEqual(audit.tail(a, np.array([[0], [3], [3], [5]], dtype="u1"), row), 2)
        with self.assertRaises(ValueError):
            audit.tail(a, a, row)

    def test_same_picture_different_events_keeps_both(self):
        events = [dict(event=s, start_frame=i*4, end_frame_exclusive=i*4+4)
                  for i, s in enumerate(("ab", "cd"))]
        layers = [dict(event=x["event"], role="primary", identity="Z", width="416", height="232",
                       first="0", end="3", source_frames="3") for x in events]
        db = {"Z": dict(frames="3", raw_sha256="abc")}
        with patch.dict(audit.SCOPE, {99: (2, 2, 8)}):
            rows = audit.coverage(99, events, {}, layers, db)
            self.assertEqual([(x["start"], x["hold"]) for x in rows], [(0, 1), (4, 1)])
            for bad in [[events[0], dict(events[1], event="ab")], [events[0], dict(events[1], start_frame=5)]]:
                with self.assertRaises(ValueError):
                    audit.coverage(99, bad, {}, layers, db)
            for bad in [dict(first="1"), dict(end="4"), dict(height="288")]:
                with self.assertRaises(ValueError):
                    audit.coverage(99, events, {}, [layers[0], dict(layers[1], **bad)], db)

    def test_unbound_hold_is_not_invented(self):
        event = dict(event="ab", start_frame=0, end_frame_exclusive=4)
        with self.assertRaises(ValueError):
            audit.coverage(8, [event], {"ab": dict(render_frame_count=4, video_extension_policy="loop")}, [], {})
