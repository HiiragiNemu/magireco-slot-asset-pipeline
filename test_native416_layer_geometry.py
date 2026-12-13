from pathlib import Path
import tempfile
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_layer_geometry as geo
from tools.frida_runtime_probe import build_audio_base_masters as masters
from tools.frida_runtime_probe import composition_contract as contract


class LayerGeometryTests(unittest.TestCase):
    def test_only_full_identity_rectangle(self):
        z = dict(position=[512, 288], pivot=[512, 288], scale=[1, 1], layer_width=1024,
                 layer_height=576, final_scale=1, rotation=0, position_z=0, pivot_z=0,
                 opacity=1, layer_flags_hex="0x077e")
        self.assertEqual(geo.rectangle(z), [0, 0, 1024, 576])
        for key, value in dict(pivot=[0, 0], layer_width=256, opacity=.5, position_z=1,
                               scale=[2, 2], rotation=90, final_scale=0, layer_flags_hex="0x077f").items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                geo.rectangle(dict(z, **{key: value}))

    def test_opaque_base_comparison_checks_worst_frame(self):
        a = np.full((3, 2, 4), 255, np.uint8)
        y = np.full(a.shape, 90, np.uint8)
        rgb = np.repeat(y[..., None], 3, axis=3)
        self.assertEqual(geo.verify_base(y, "x", rgb, a)["matched"], 3)
        y[1] += 8
        with self.assertRaisesRegex(ValueError, "base mismatch"):
            geo.verify_base(y, "x", rgb, a)
        with self.assertRaisesRegex(ValueError, "opaque"):
            geo.verify_base(y, "x", rgb, a-1)

    def test_all_legacy_overlay_hashes_block_reuse_but_not_archive(self):
        self.assertEqual(len(contract.LEGACY_SCREEN_INPUTS), 18)
        self.assertIn("ac1104_lev_c009", contract.LEGACY_SCREEN_INPUTS.values())
        for digest in contract.LEGACY_SCREEN_INPUTS:
            clip = dict(dgm_name="alias", source_sha256=digest.lower())
            item = dict(dgm_name="alias", role="screen_overlay")
            manifest = dict(event="renamed", clips=[clip], composition_plan=dict(clips=[item]),
                            video_composition_model="timed_full_frame_layers")
            for role in ("screen_overlay", "loop_screen_overlay"):
                item["role"] = role
                with self.assertRaisesRegex(RuntimeError, "HOLD_LEGACY_SCREEN"):
                    contract.require_resolved_movie_clock(manifest)
                with self.assertRaisesRegex(RuntimeError, "HOLD_LEGACY_SCREEN"):
                    masters._load_clean_visual_binding(manifest=manifest, manifest_path=Path("unread"),
                                                       event="renamed", clean_visual=Path("unread"))
                self.assertEqual(contract.composition_contract_projection(manifest)["event"], "renamed")
            item["role"] = "background"
            contract.require_resolved_movie_clock(manifest)
            item["role"] = "screen_overlay"
            clip["source_sha256"] = "0"*64
            contract.require_resolved_movie_clock(manifest)

    def test_utf8_edition_list_can_pin_metadata_without_reading_media(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            data = b"{}"
            (p/"摘要.json").write_bytes(data)
            name = "十人变身合集（不含抽卡段）_ac5101__none.mp4"
            row = geo.sha(data)+"  摘要.json\n"
            media = "0"*64+"  "+name+"\n"
            manifest = p/"SHA256SUMS.txt"
            for codec in ("utf-8", "utf-8-sig"):
                sums = (row+media).encode(codec)
                manifest.write_bytes(sums)
                pins = {}
                self.assertEqual(geo.readback(p, pins, ".", geo.sha(sums), ["摘要.json"]), [{}])
                self.assertEqual(set(pins), {str(manifest), str(p/"摘要.json")})
            for bad in (row, "!"*64+"  title.mp4\n", "0"*64+" title.mp4\n"):
                sums = (row+bad).encode()
                manifest.write_bytes(sums)
                with self.assertRaises(ValueError):
                    geo.readback(p, {}, ".", geo.sha(sums), ["摘要.json"])

    def test_reports_require_both_digests(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            data = b"{}"
            (p/"m.json").write_bytes(data)
            sums = (geo.sha(data)+"  m.json\n").encode()
            (p/"SHA256SUMS.txt").write_bytes(sums)
            args = ".", geo.sha(sums), ["m.json"]
            self.assertEqual(geo.readback(p, {}, *args), [{}])
            (p/"m.json").write_bytes(b"[]")
            with self.assertRaises(ValueError):
                geo.readback(p, {}, *args)
            (p/"SHA256SUMS.txt").write_bytes(b"")
            with self.assertRaises(ValueError):
                geo.readback(p, {}, *args)


if __name__ == "__main__":
    unittest.main()
