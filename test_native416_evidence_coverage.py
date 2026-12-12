import struct
import unittest
from unittest.mock import patch

from tools.frida_runtime_probe import audit_ac0101_native416_evidence as audit
from tools.frida_runtime_probe import build_native416_review_coverage as coverage


class EvidenceTests(unittest.TestCase):
    def test_motion_key_not_child_zero(self):
        node = dict(time_remap_pointer=None, motions=[
            dict(is_z2d_motion=True, keys=[dict(floats=[6, 60, 6, 35, 6, 35, -1])])])
        cut = dict(instance_offset_frames=0, cut_start_frame=0, cut_end_frame=44)
        self.assertEqual(audit.parent_key(cut, node)[0], 6)
        with self.assertRaises(ValueError):
            audit.parent_key(dict(cut, instance_offset_frames=10), node)
        with self.assertRaises(ValueError):
            audit.parent_key(cut, dict(node, time_remap_pointer="0x1"))
        node["motions"][0]["keys"][0]["floats"][2] = 7
        with self.assertRaises(ValueError):
            audit.parent_key(cut, node)

    def test_resource_number_is_not_request_id(self):
        row = dict(function_name="reqSound", sound_code_name="26803_bur", sound_request_id="8345",
                   exec_frame="0", sound_request_match_count="1", callback_offset=0, z2d_name="cap")
        raw = bytes.fromhex("000000000f8fe5ef08726571536f756e6400010309") + b"26803_bur"
        self.assertEqual(audit.callback_id(raw, row), 8345)
        for invalid in (raw[1:], raw + raw, raw.replace(b"26803", b"26802")):
            with self.assertRaises(ValueError):
                audit.callback_id(invalid, row)

    def test_sample_count_uses_ogg_page_structure(self):
        def page(seq, flags, samples, payload):
            return (b"OggS\x00" + struct.pack("<BQIII", flags, samples, 9, seq, 0)
                    + bytes([1, len(payload)]) + payload)
        head = page(0, 2, 0, b"\x01vorbis" + bytes(5) + struct.pack("<I", 48000))
        tail = page(1, 4, 499681, b"dataOggS")
        self.assertEqual(audit.ogg_samples(head + tail), 499681)
        for bad in (b"", head, head + tail[:-1], head + tail + tail, head + page(2, 4, 4, b"more")):
            with self.assertRaises(ValueError):
                audit.ogg_samples(bad)

    def test_old_ledger_is_not_a_release_approval(self):
        overlay = {"state": "PRODUCED_REVIEW_CANDIDATE_REAUDIT_PENDING"}
        self.assertEqual(coverage.classify("ac0005", "P1_", overlay, [1]), "HUMAN_PLAYBACK_REQUIRED")
        self.assertEqual(coverage.classify("ac7109", "P3_", {}, []), "CLASSIFICATION_PENDING")
        for family in coverage.QUARANTINE:
            with self.assertRaises(ValueError):
                coverage.classify(family, "P1_", overlay, [1])
        with self.assertRaises(ValueError):
            coverage.classify("ac0005", "P1_", overlay, [])

    @patch.object(coverage, "read_sound_divide_values", return_value=("build", {}))
    def test_missing_sound_row_cannot_pass_as_silence(self, _):
        route = dict(kind="7", row_index="0", selector_raw="1", code_ascii_le="12345678",
                     code_hex="0x3837363534333231", route_status="ok", scene_name="demo_001", base_name="demo")
        event = dict(event_key="12345678", primary_animation="demo_001", root="demo", audio_component_count="1")
        with self.assertRaisesRegex(ValueError, "missing or extra"):
            coverage.screen([route], [event], [], {}, None, None)
        with self.assertRaisesRegex(ValueError, "event/code"):
            coverage.screen([route, route], [event], [], {}, None, None)
        event["audio_component_count"] = "0"
        self.assertEqual(coverage.screen([route], [event], [], {}, None, None), ([], {}))
