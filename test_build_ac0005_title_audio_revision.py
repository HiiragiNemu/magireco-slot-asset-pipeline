import unittest

import numpy as np

from tools.frida_runtime_probe import build_ac0005_title_audio_revision as se


class TitleAudioTests(unittest.TestCase):
    def setUp(self):
        self.routes = [dict(kind="4", row_index=str(i), selector_raw="0", route_status="ok",
                            scene_name=name, code_ascii_le=key)
                       for i, (name, key) in enumerate(se.KEYS.items())]
        self.events = [dict(primary_animation=name, event_key=key,
                            sound_request_ids="" if i else "679",
                            audio_component_count="0" if i else "1")
                       for i, (name, key) in enumerate(se.KEYS.items())]
        self.req = dict(request_id="679", reqdata_ref_id_a="679", reqdata_type="6",
                        reqdata_count="1", smz_media="bank")
        common = dict(primary_animation="ac0005_001", event_key="*LcFELU7", ogg_name="title.ogg",
                      duration_ms="4926", ogg_duration_match="yes", smz_media="bank")
        self.s = dict(common, request_id="679", sound_code="2300")
        self.c = dict(common, parent_request_id="679", leaf_request_id="679", leaf_sound_code="2300",
                      start_ms="0", smz_matches_leaf_request="yes", reqdata_type="6")

    def check(self, components):
        se.check_event_tables(self.routes, self.events, [self.s], components, [self.req], "title.ogg")

    def test_exact_join_rejects_wrong_key_wrong_start_and_repeats(self):
        self.check([self.c])
        for rows in ([], [self.c, self.c], [dict(self.c, start_ms="60")],
                     [dict(self.c, event_key="*LcFZLad")], [dict(self.c, leaf_sound_code="551")]):
            with self.assertRaises(ValueError):
                self.check(rows)
        self.events[1]["sound_request_ids"] = "679"
        with self.assertRaisesRegex(ValueError, "event sound set"):
            self.check([self.c])

    def test_no_cut_at_title_boundary_and_no_second_play(self):
        source = np.full((se.SE_SAMPLES, 2), 0.1, dtype="f")
        pcm = np.zeros((se.SAMPLES, 2), dtype="f")
        pcm[:len(source)] = source
        self.assertAlmostEqual(se.check_audio(source, pcm)["zero_delay_similarity"], 1)
        pcm[-1024:] = 0.2
        with self.assertRaises(ValueError):
            se.check_audio(source, pcm)
        pcm[160000:] = 0
        with self.assertRaises(ValueError):
            se.check_audio(source, pcm)
