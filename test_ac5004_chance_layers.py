import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac5004_chance_layers as chance


class ConnectChance(unittest.TestCase):
    def test_unresolved_only_wait(self):
        manifest, rows = {}, []
        for i in range(7):
            event = f"ac5004_{i+1:03}"
            manifest[event] = dict(info=str(7080+i), key="abc", kind="139", code="x", routes=f"{i}:0",
                                   secondary="", control="", overlays="")
            rows.append(dict(row_index=str(i), scene_name=event, event_info_index=str(7080+i),
                             route_status="ok", selector_raw="0", base_name="ac5004", kind="139",
                             resolved_events=event if i < 6 else "", resolved_source_count="1" if i < 6 else "0",
                             code_ascii_le="abc", code_hex="x"))
        self.assertEqual(chance.routes(rows[::-1], manifest), list(manifest))
        with self.assertRaises(ValueError):
            chance.routes(rows[:-1], manifest)
        rows[2]["resolved_events"] = ""
        with self.assertRaises(ValueError):
            chance.routes(rows, manifest)

    def test_wrapped_wait_not_an_extra_clip(self):
        self.assertEqual(chance.loop_coverage(150, 276), list(range(30, 120))+list(range(36)))
        for span in ((0, 120), (150, 269), (151, 276)):
            with self.assertRaises(ValueError):
                chance.loop_coverage(*span)

    def test_delay_keeps_subframe_part_and_checks_alias(self):
        row = dict(request_id="2059", reqdata_index="1", code_name="a", request_offset_hex="0x3",
                   reqdata_ref_id_a="2058", reqdata_ref_id_b="2058", smz_media="x", marker_count="0",
                   fade_extra_hex="", ducking_extra_hex="")
        row.update({f"u32_{i:02}": v for i, v in enumerate([20, 0, 1, 747, 0, 1, *([16777472]*4)])})
        labels = {"2059": dict(code_name="a", request_offset_hex="0x3"), "2058": dict(first_smz_media="x")}
        self.assertEqual(chance.channels(row, "2059", 1, "2058", labels), 35856)
        for diff in [dict(u32_03=733), dict(reqdata_ref_id_b="2056"), dict(ducking_extra_hex="03")]:
            with self.assertRaises(ValueError):
                chance.channels(dict(row, **diff), "2059", 1, "2058", labels)

    def test_layer_and_sound_boundaries(self):
        voice = np.ones((2, 2), np.float32)
        x = chance.schedule("2845", voice, "choice", 150)
        self.assertEqual((x["local_sample"], x["destination_sample"]), (32000, 272000))
        voice[:] = 0
        with self.assertRaises(ValueError):
            chance.schedule("2845", voice, "choice", 150)

    def test_zero_only_truncation_and_no_leakage(self):
        tracks = {k: np.ones((n, 2), "<f4")*.1 for k, n in
                  zip(chance.SOUNDS, (218816, 300224, 405696, 199426, 146368), strict=True)}
        tracks["2051"] = np.pad(tracks["2051"], ((0, 54185), (0, 0)))
        chapters = [dict(event=str(i), parent_request=k, title_name="title")
                    for i, k in enumerate(chance.PARENTS)]
        pcm, records, cues, _ = chance.mix(chapters, tracks)
        self.assertEqual(len(cues), 17)
        self.assertEqual(len(pcm), 1087*1600)
        self.assertEqual([x["start_frame"] for x in records], [0, 150, 300, 450, 600, 811])
        self.assertAlmostEqual(float(pcm[150*1600, 0]), .1)
        self.assertEqual(int(np.flatnonzero(pcm[:, 0])[-1])+1, 811*1600+35856+405696)
        tracks["2051"][240000, 1] = 1e-12
        with self.assertRaises(ValueError):
            chance.mix(chapters, tracks)
        with self.assertRaises(ValueError):
            chance.mix(chapters, {k: v for k, v in tracks.items() if k != "2845"})
