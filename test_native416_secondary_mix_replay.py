import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_native416_secondary_mix_replay as mix


class SecondaryMixReplay(unittest.TestCase):
    def test_sample_edges_are_exclusive(self):
        self.assertEqual(mix.overlap(8, 12, 12, 16), 0)
        self.assertEqual(mix.overlap(1993600, 2037701, 1859200, 2005529), 11929)
        self.assertEqual(mix.overlap(2577600, 2679797, 2492800, 2684800), 102197)
        with self.assertRaises(ValueError):
            mix.overlap(15, 14, 13, 16)

    def test_branch_membership_not_event_suffix_or_slot(self):
        self.assertFalse(mix.route_keys("0:4|3:4") & mix.route_keys("1:5|4:5"))
        self.assertEqual(mix.route_keys("0:4|3:4") & mix.route_keys("1:5|3:7"), {3})
        for text in ["0:3|0:3", "4", "-1:2", "5:6:7", "0:2|"]:
            with self.assertRaises(ValueError):
                mix.route_keys(text)

    def test_exact_clock_rejects_child_only_and_bgm(self):
        chapter = dict(start_frame=10, end_frame_exclusive=12, event="evt")
        cue = dict(unit="evt", start_sample=1600, destination_sample=17600, bus="VOICE", basis="parent_frame")
        self.assertEqual(mix.clock(cue, chapter), (17600, 19200))
        self.assertEqual(mix.clock(dict(cue, start_sample=48, destination_sample=16048, bus="SE",
                                       original_ms=1, basis="event_ms"), chapter), (16048, 19200))
        for bad in [dict(basis="child_local"), dict(bus="BGM"), dict(unit="x"),
                    dict(start_sample=1, destination_sample=16001), dict(destination_sample=19200),
                    dict(bus="SE", basis="event_ms", original_ms=0)]:
            with self.assertRaises(ValueError):
                mix.clock({**cue, **bad}, chapter)

    def test_visual_end_is_not_a_sound_stop(self):
        site = dict(request="1040", event="e", host="h", bus="SE", frame="1", sample="1600",
                    cut_frames="1", cut_offset="1", sound_id="4", scene="ANTEN")
        item = dict(samples=2400, sha256="123", sound_id=4, bus="SE", path="f")
        hold = dict(group="8", request="1040", event="e", host="h", sha256="123", auto_add="False",
                    sample="1600", cosine="0.001", lag="0")
        chapter = dict(event="e", start_frame=0, end_frame_exclusive=3)
        wave = np.ones((2400, 2), np.float32)
        wrong_alias = dict(request="99", sound_id=5, sha256="abc", pcm_sha256=mix.sha(wave))
        with patch.object(mix.history, "link"), patch.object(mix.limit, "audio", return_value=wave), \
                patch.object(mix.sec, "match_position", return_value={"cosine": .001, "lag": 0}):
            def resolve(r, c, j):
                return mix.candidate(site, dict(event="e", routes="0:5"), item, r, c, j, None, {})
            row, overlaps = resolve(hold, chapter, [])
            self.assertEqual((row["beyond_visual"], row["remaining"], overlaps), (800, 800, []))
            self.assertFalse(row["actual_playback_known"] or row["auto_add"])
            for r, c, j in [(dict(hold, auto_add="True"), chapter, []),
                            (hold, dict(chapter, end_frame_exclusive=2), []), (hold, chapter, [wrong_alias])]:
                with self.assertRaises(ValueError):
                    resolve(r, c, j)
