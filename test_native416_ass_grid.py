import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from tools.frida_runtime_probe import audit_native416_ass_grid as audit


class AssGridTests(unittest.TestCase):
    def test_original_rounding_and_float_legacy_clock_are_distinct(self):
        self.assertEqual(audit.script_frame(104*1000/30), (105, 105))
        self.assertEqual(audit.script_frame(51700), (1551, 1552))
        self.assertEqual(audit.script_frame(51710), (1552, 1552))
        self.assertEqual(audit.script_frame(0), (0, 0))

    def test_include_last_sample_and_exact_caption_host(self):
        q = dict(basis=audit.PARENT["ac4903"], bus="VOICE", samples=1601, destination_sample=12*1600)
        self.assertEqual(audit.source_span("ac4903", 10, 4, (2, 3), q), (12, 14))
        self.assertEqual(audit.source_span("ac4903", 10, 10, (2, 9), q), (12, 19))
        for late in [dict(q, basis="child_local"), dict(q, bus="SE"), dict(q, destination_sample=19201),
                     dict(q, samples=3201), dict(q, samples=0)]:
            with self.assertRaises(ValueError):
                audit.source_span("ac4903", 10, 4, (2, 3), late)

    def test_mokyu_requires_both_parts_and_match_to_parent(self):
        item = dict(event="ac0915_011", layers=[
            dict(parent_z2d="ac8002_chance_btn_mokyu", event_start_frame=i, event_end_frame_inclusive=i+47)
            for i in (0, 48)])
        x = dict(voice_request_id=8209, z2d_name="ac8002_chance_btn_mokyu", start_frame=0,
                 parent_host_end_frame_inclusive=95)
        self.assertEqual(audit.host_span({}, item, x), (0, 96))
        with self.assertRaises(ValueError):
            audit.host_span({}, item, dict(x, start_frame=1))
        with self.assertRaises(ValueError):
            audit.host_span({}, dict(item, layers=item["layers"][:1]), x)

    def test_binding_and_actor_text_survive_retime(self):
        x = dict(zh="黑羽：可恶！", new_start=104, retained=True,
                 base=90, end_ms=2000, start_cs=346, end_cs=500)
        text = "[Events]\nDialogue: 0,0:00:03.47,0:00:05.00,Default,,0,0,0,,黑羽：可恶！\n"
        with TemporaryDirectory() as d:
            path = Path(d)/"edit.ass"
            path.write_text(text, encoding="utf-8-sig")
            self.assertEqual(audit.script_bytes(path, "zh", [x]).decode("utf-8-sig"), text.replace("3.47", "3.46"))
            with self.assertRaises(ValueError):
                audit.script_bytes(path, "zh", [dict(x, zh="黑：可恶！")])
            self.assertEqual(path.read_text(encoding="utf-8-sig"), text)

    def test_concurrent_dialogue_check_uses_both_identities(self):
        windows = [dict(page=i, old_start=s+1, old_end=e, rendered_start=s+1, rendered_end=e,
                        new_start=s, new_end=e) for i, s, e in [(1, 0, 21), (2, 16, 40)]]
        points = audit.points_for(windows, 40)
        self.assertTrue({0, 1, 15, 16, 17, 20, 21, 39} <= set(points))
        self.assertEqual(audit.active(windows, "new", 16), (1, 2))
        self.assertEqual(audit.active(windows, "rendered", 16), (1,))
        self.assertEqual(audit.active(windows, "new", 21), (2,))
        self.assertEqual(audit.expression(list(range(512))).count("eq("), 512)
        with self.assertRaises(ValueError):
            audit.expression([])

    def test_no_acceptance_based_only_on_text_presence(self):
        pages = [dict(page=1, rendered_start=1, rendered_end=3, new_start=0, new_end=3)]
        pts = [0, 1, 2]
        clean = np.zeros((3, 20, 20), dtype="u1")
        expected = clean.copy()
        expected[1:, :10] = 240
        updated = expected.copy()
        updated[0] = updated[1]
        rows = audit.check_pixels(pts, pages, clean, expected, expected, updated)
        self.assertEqual([r["changed_pixels"] for r in rows], [200, 0, 0])
        with self.assertRaises(ValueError):
            audit.check_pixels(pts, pages, clean, expected, expected[:, ::-1], updated)
        with self.assertRaises(ValueError):
            audit.check_pixels(pts, pages, clean, expected, expected, expected)
