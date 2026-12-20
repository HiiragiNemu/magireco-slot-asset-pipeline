import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_ac5102_content_closure as p


class CoverageTests(unittest.TestCase):
    def test_exclusive_end_and_nearest_later_accepted_play_only(self):
        self.assertEqual(p.measure(10, 90, 100, []), ("FITS", 90))
        self.assertEqual(p.measure(10, 30, 100, [40]), ("FITS", 30))
        self.assertEqual(p.measure(10, 100, 100, [7, 73, 30]), ("LATER_PLAY", 20))
        self.assertEqual(p.measure(10, 91, 100, [0]), ("PARENT_END", 90))
        self.assertEqual(p.measure(10, 91, 100, [10, 13]), ("TIE_UNRESOLVED", 0))
        for start, n, peers in ((100, 1, []), (10, 0, []), (1, 10, [-1]), (2, 15, [100])):
            with self.assertRaises(ValueError):
                p.measure(start, n, 100, peers)

    def test_identical_pcm_shorter_copy_has_own_request_and_is_not_transferable(self):
        refs = {q: dict(last_above_floor="4") for q in ("a", "b")}
        x = dict(request="a", samples=5, prefix_under_test=4, pcm_sha256="same", event="first", bus="SE")
        y = x | dict(request="b", event="second", prefix_under_test=5)
        hits = [x | {"request": "1"}, y | {"request": "2"}]
        mapping = {"1": refs["a"], "2": refs["b"]}
        a, b = p.summarize(hits, mapping, "request")
        self.assertTrue(a["peak_in_uncovered"])
        self.assertFalse(b["peak_in_uncovered"])
        pcm, = p.summarize(hits, mapping, "pcm_sha256")
        self.assertEqual(pcm["best_sites"], "second:2")
        self.assertFalse(pcm["transfer_approved"])
        with self.assertRaisesRegex(ValueError, "alias"):
            p.shared([x, y | dict(bus="VOICE")], refs)

    def test_same_event_two_tied_requests_neither_wins(self):
        s = dict(family="ac5102", event="e", bus="SE", slot="4", blocked="False", projected="0",
                 nominal="0", source_sha256="a", length="100", parent_frames="1", origin="event", sound_id="3")
        hits = [s | {"request": q} for q in ("9", "10")]
        events = {"e": dict(column="4", frames="1")}
        refs = {z["request"]: dict(**z, sites="1", sha256="a", samples="100", pcm_sha256="x") for z in hits}
        coll = [dict(family="ac5102", event="e", a_request="10", b_request="9")]
        for order in (hits, hits[::-1]):
            out = p.coverage(order, refs, events, coll, [])
            self.assertEqual([z["prefix_under_test"] for z in out], [0, 0])
        with self.assertRaisesRegex(ValueError, "collision"):
            p.coverage(hits, refs, events, [], [])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            p.coverage(hits+hits, refs, events, coll, [])

    def test_preparation_no_next_play_is_unknown_not_zero(self):
        rows = [dict(row="2", col_2="a", col_4="b", traversal_proven="False")]
        x = dict(event="a", request="1", bus="VOICE", slot="8", past_parent=6, column="2", samples=10)
        y = dict(event="b", slot="29", column="4", request="2", start=4)
        record, = p.challenge(rows, [x, y], {}, {})
        self.assertIsNone(record["gap_needed_if_replaced"])
        data = np.ones((10, 2), dtype=np.float32)
        refs = {"1": dict(path="local", sha256="ogg", pcm_sha256=p.sha(data))}
        with patch.object(p.slots.base.ogg, "exact", return_value=data):
            record, = p.challenge(rows, [x, y | {"slot": "8"}], refs, {})
        self.assertEqual(record["gap_needed_if_replaced"], 2)
        self.assertAlmostEqual(record["energy_after_if_replaced"], 0.2)
        self.assertFalse(record["delay_allowed"])
        with self.assertRaisesRegex(ValueError, "missing"):
            p.challenge(rows, [x], refs, {})

    def test_all_four_prompts_and_the_exceptional_body_clock_are_required(self):
        buttons, sites = [], []
        for j, (button, sound, _, _) in enumerate(p.audio.prompts.BUTTONS.values()):
            for i in range(3):
                event = f"{i}{j}"
                voice = str(800+j)
                special = event == "13"
                buttons.append(dict(event=event, frame="2", speaker_code="mad", button=button,
                                    base_signature=str(i), frames="25", voice_request=voice, se_request=sound,
                                    body_clock="different" if special else str(i), voice_sha256=voice))
                for q, bus, slot in ((voice, "VOICE", "29"), (sound, "SE", "25")):
                    sites.append(dict(event=event, bus=bus, request=q, source_sha256=q, pcm_sha256=q,
                                      start=3200, slot=slot, condition="FITS"))
        (cap,), singles = p.button_scope(buttons, sites)
        self.assertEqual(cap["required_in_all"], "13")
        self.assertEqual(cap["four_event_subsets"], 6)
        self.assertTrue(all(x["missing_pcm"] == 6 for x in singles))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            p.button_scope(buttons[1:], sites)


if __name__ == "__main__":
    unittest.main()
