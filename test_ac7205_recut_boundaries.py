import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac7205_recut_boundaries as audit


class NewsRecutBoundaries(unittest.TestCase):
    def test_byte_alias_does_not_turn_a_loop_into_a_still(self):
        self.assertEqual(audit.loop_keys([1, 2], [1, 2], 5), [1, 2, 1, 2, 1])
        self.assertEqual(audit.loop_keys([1], [2, 3], 4), [1, 2, 3, 2])
        for bad in [([], [1], 1), ([1], [], 2), ([1, 2], [1], 1)]:
            with self.assertRaises(ValueError):
                audit.loop_keys(*bad)

    def test_decoded_master_uses_old_positions_after_omissions(self):
        self.assertEqual(audit.legacy_offsets({"a": 0, "b": 1, "c": 9}, {"a": 0, "c": 1}),
                         {"a": 0, "c": 9})
        for proposed in [{"c": 1}, {"b": 1, "a": 0}]:
            with self.assertRaises(ValueError):
                audit.legacy_offsets({"a": 0, "b": 1}, proposed)

    def test_luma_delta_widens_before_subtraction(self):
        y = np.array([255, 0, 0, 0], dtype=np.uint8).reshape(-1, 1, 1)
        self.assertEqual(audit.delta_means(y, 2, 4, [0, 1]), (0, 127.5))
        for refs in [[0], [2, 3], [-1, 1]]:
            with self.assertRaises(ValueError):
                audit.delta_means(y, 2, 4, refs)

    def test_no_rounded_voice_or_unverified_bus(self):
        q = dict(bus="VOICE", original_ms=33, start_sample=1600, basis="parent_frame", source="x", sound_id=4)
        src = dict(volume_bus="VOICE", strict_no_bgm_disposition="RETAIN_VERIFIED_VOICE",
                   path="x", sound_id=4, start_ms=33)
        audit.clock(q, src)
        for change in (dict(bus="BGM"), dict(start_sample=1584), dict(basis="child"), dict(source="y")):
            with self.assertRaises(ValueError):
                audit.clock(dict(q, **change), src)

    def test_millisecond_effect_is_not_quantized_to_nearest_frame(self):
        src = dict(volume_bus="SE", strict_no_bgm_disposition="RETAIN_VERIFIED_SE",
                   path="x", sound_id=4, start_ms=680)
        q = dict(bus="SE", original_ms=680, start_sample=32640, basis="event_ms", source="x", sound_id=4)
        audit.clock(q, src)
        with self.assertRaises(ValueError):
            audit.clock(dict(q, start_sample=32000), src)

    def test_end_covers_key_and_full_recording_without_crossing_next_chapter(self):
        old, new, tracks, hosts, pages, captions = {}, {}, [], [], [], {}
        for i in range(5):
            e = str(i)
            old[e] = dict(start_frame=i*7)
            new[e] = dict(start_frame=i*5, end_frame_exclusive=i*5+5)
            pages.append(dict(event=e, start=i*7+1, end=i*7+4, host=e, requests=e))
            hosts.append(dict(event=e, host=e, fields="[1, 2]", status="STRUCTURAL_KEY"))
            tracks.append(dict(event=e, bus="VOICE", request=e, total_samples=3201,
                               proposed_sample=(i*5+1)*1600))
            captions[e, "ja"] = captions[e, "zh"] = e
        args = (dict(captions=dict(page_windows=pages)), captions, hosts, tracks, old, new)
        self.assertEqual(audit.windows(*args)[-1]["end"], 24)
        tracks[4]["total_samples"] = 6401
        with self.assertRaises(ValueError):
            audit.windows(*args)
