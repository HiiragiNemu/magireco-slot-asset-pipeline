import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_ac5102_selection as a


class SelectionTests(unittest.TestCase):
    def test_old_lookup_is_not_the_selector_authority(self):
        rows, events = [], {}
        for mask, count in a.MASKS.items():
            for _ in range(count):
                i = 0 if not rows else int(rows[-1]["row_index"])+1
                for c in mask:
                    name = f"event_{i}_{c}"
                    events[name] = dict(family=a.F, kind="142", info=name, key="abc", code="xyz",
                                        secondary="", overlays="", control="", routes=f"{i}:{c}")
                    rows.append(dict(scene_name=name, row_index=str(i), selector_raw=str(c),
                                     selector_1based=str(c+1), base_name=a.F, kind="142", route_status="ok",
                                     event_info_index=name, code_ascii_le="abc", code_hex="xyz",
                                     resolved_source_count="0", resolved_events=""))
        matrix, cols = a.selectors(rows, events)
        self.assertEqual((len(matrix), len(cols)), (180, 650))
        for bad in (rows[:-1], rows + rows[:1], [dict(rows[0], code_hex="other")]+rows[1:]):
            with self.assertRaises(ValueError):
                a.selectors(bad, events)

    def test_exact_callback_encoding_does_not_accept_other_times(self):
        self.assertEqual(len(a.signal_block("@MCB", 13)), 124)
        self.assertEqual(a.signal_block("@TA1", 0)[-8:], b"\x05@TA1\0\0\0")
        for label, frame in (("@MCB", 0), ("@MCB", 8), ("@TA1", 9), ("@MSR", 449)):
            with self.assertRaises(ValueError):
                a.signal_block(label, frame)

    def test_sound_tail_and_parent_start_are_both_required(self):
        cut = dict(cut_frames="97", address="p", sha256="cut")
        hosts = dict(voice=dict(sha256="z", start="5", key_offset="1120"))
        row = dict(origin="primary", bus="VOICE", request="7064", sha256="sample", host="voice",
                   host_sha256="z", key_offset="1120", parent_frame="5", clock="parent_frame",
                   render_allowed="False", cut_sha256="cut", address="p", parent_frames="97",
                   start_sample="8000", samples="159621", end_sample="167621", past_primary="12421",
                   past_own_cut="12421", timing="REVIEW_STOP_OR_CARRY")
        self.assertEqual(a.audio_key(row, cut, hosts)[-2:], (8000, 167621))
        for changes in (dict(past_primary="0"), dict(parent_frame="0"), dict(clock="child_frame"),
                        dict(timing="INSIDE_BOUNDS_ONLY"), dict(bus="BGM"), dict(render_allowed="True")):
            with self.assertRaises(ValueError):
                a.audio_key(dict(row, **changes), cut, hosts)

    def test_selector_cell_with_no_local_layers_does_not_count_as_an_edit(self):
        row, = a.row_report({9: {0: "a", 4: "b", 7: "c"}},
                            {x: dict(tails=int(x == "b"), voice_tails=0) for x in "abc"})
        self.assertEqual((row["col_7"], row["events_with_audio_tails"]), ("c", "b"))
        self.assertFalse(row["traversal_proven"] or row["render_allowed"])
        with self.assertRaises(ValueError):
            a.row_report({0: {0: "a", 7: "c"}}, {})
        with self.assertRaises(ValueError):
            a.signatures(100, [], None, [])

    def test_button_voice_timing_and_repeated_requests_are_not_deduplicated(self):
        base = (5, 0, "action", "node", "z")
        button = (47, 0, "button", "button-node", "btn-z")
        voice = ("VOICE", "primary", "2768", "wav", 1600, 24001)
        before = a.signatures(39, [base], ("@MCB", 13), [voice])
        for parts, signal, keys in (([base, button], ("@MCB", 13), [voice]), ([base], None, [voice]),
                                    ([base], ("@MCB", 13), [voice, voice]),
                                    ([base], ("@MCB", 13), [voice[:-2]+(0, 22401)])):
            after = a.signatures(39, parts, signal, keys)
            self.assertEqual(before[0], after[0])
            self.assertNotEqual(before[1], after[1])
        self.assertNotEqual(before[0], a.signatures(40, [base], None, [voice])[0])

    def test_matching_populated_nodes_do_not_authorize_removal(self):
        rows = [dict(event=i, comparison_signature="same", frames=39, slot_shape=i) for i in ("a", "b")]
        entry, = a.candidates(rows + [dict(comparison_signature="")]*2)
        self.assertEqual(entry["members"], "a|b")
        self.assertFalse(entry["same_empty_slot_layout"] or entry["remove_allowed"])

    def test_repeated_frame_within_one_clip_is_not_cross_clip_overlap(self):
        sources = [dict(identity=k, frames=3) for k in ("A", "B")]
        stats = dict(sha256="raw", sha_pairs="seq", ignored_sfa_packets=0)
        clips = [(None, np.array([[0], [1], [1]]), ids, stats) for ids in ("aab", "bcc")]
        with patch.object(a.geo.duo.overlay, "containers", return_value={}), \
                patch.object(a.base, "decode_one", side_effect=clips):
            result = a.compare_frames({"A": {}, "B": {}}, {}, sources)
        self.assertEqual(result, dict(decoded_frames=6, unique_yuv_alpha=3, exact_shared_keys=1))
        self.assertEqual([x["shared_frames"] for x in sources], [1, 1])
        self.assertEqual([x["same_frame_sources"] for x in sources], ["B", "A"])
        self.assertEqual([x["nonzero_alpha_frames"] for x in sources], [2, 2])
