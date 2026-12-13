import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac0906_overlay_tails as audit


class SmallKyubey(unittest.TestCase):
    def test_pair_by_verified_event_not_appearance(self):
        events, routes = {}, []
        for n in range(6):
            e = f"event{n}"
            events[e] = dict(kind="31", info=str(n), code=e, key=e, control="", secondary="", overlays="",
                             routes=f"{n}:0|{n+6}:1")
            for sel in (0, 1):
                routes.append(dict(base_name="ac0906", scene_name=e, kind="31", row_index=str(n+6*sel),
                                   selector_raw=str(sel), code_hex=e, code_ascii_le=e, event_info_index=str(n),
                                   resolved_events=e, resolved_source_count="1", route_status="ok"))
        self.assertEqual(audit.paired(routes[::-1], events), list(events))
        for update in (dict(selector_raw="0"), dict(row_index="0"), dict(event_info_index="99")):
            with self.assertRaises(ValueError):
                audit.paired([*routes[:-1], routes[-1] | update], events)

    def test_parent_cut_would_clip_call(self):
        wave = np.ones((59029, 2), dtype="<f4")
        data = audit.clocks(wave, 50, 70, 71)
        self.assertEqual(data["signal_frames"], 87)
        self.assertEqual(data["past_movie"], 27029)
        self.assertEqual(data["past_cut"], 25429)
        wave[33600:] = 0
        self.assertEqual(audit.clocks(wave, 50, 70, 71)["past_cut"], 0)
        wave[-1, 1] = 1e-20
        self.assertEqual(audit.clocks(wave, 50, 70, 71)["past_cut"], 25429)

    def test_short_file_origin_does_not_license_generic_padding(self):
        a = [dict(pts=128, nb_samples=14401)]
        self.assertEqual(audit.decoder_origin("8227", 14529, 14401, a), (128, 0))
        for req, n, frames in [("8219", 14401, a), ("8227", 14529, a), ("8227", 14401, [])]:
            with self.assertRaises(ValueError):
                audit.decoder_origin(req, 14529, n, frames)

    def test_isolated_block_switch_requires_immediate_recovery(self):
        frames = [dict(pts=0, nb_samples=1024), dict(pts=1472, nb_samples=576), dict(pts=1600, nb_samples=128)]
        self.assertEqual(audit.decoder_origin("8219", 1728, 1728, frames), (0, 1))
        for i, update in [(1, dict(pts=1471)), (2, dict(pts=1601)), (2, dict(nb_samples=129))]:
            corrupt = list(frames)
            corrupt[i] = corrupt[i] | update
            with self.assertRaises(ValueError):
                audit.decoder_origin("8219", 1728, 1728, corrupt)
