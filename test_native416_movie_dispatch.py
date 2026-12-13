import json
import struct
import unittest
from unittest.mock import patch

from tools.frida_runtime_probe import audit_native416_movie_dispatch as audit


class MovieDispatchTests(unittest.TestCase):
    def setUp(self):
        self.node = dict(node_type=20, resource_index=-1, motion_count=1, parameter_payload_end_offset_hex="0x0",
                         top_level_parameter_ids=[9, 11, 14, 16, 19, 21],
                         all_parameter_ids_including_compound_children=[9, 11, 1, 2, 14, 16, 1, 2, 19, 21, 1, 2],
                         parameters=[dict(value_type=x, reference_flag=0) for x in (1, 4, 2, 4, 2, 4)])
        fields, flags = [0, 60]*3+[-1], [0, 2, 1]
        self.raw = struct.pack("<4I7f4B", 6, 0xb0102, 0, 1, *fields, *flags, 0)
        self.h = dict(fields=json.dumps(fields), flags=json.dumps(flags), key_offset="16")
        self.x = dict(family="x", event="e", role="primary", host="h", address="0x4", element="1",
                      source="x_add", identity="", first="0", end="60", status="NO_TABLE_NAME")
        self.peer = dict(self.x, source="x", identity="main:2", element="2", status="STRUCTURAL_KEY")

    def test_resource_class_148_cannot_pass_an_image_only_guard(self):
        audit.validate_node(self.node, self.raw, self.h)
        for n in (147, 148):
            z = dict(self.node, top_level_parameter_ids=[9, 11, 14, 16, 19, n])
            with self.subTest(n=n), self.assertRaises(ValueError):
                audit.validate_node(z, self.raw, self.h)
        self.node["parameters"][-1]["reference_flag"] = 1
        with self.assertRaises(ValueError):
            audit.validate_node(self.node, self.raw, self.h)

    def test_unparsed_tail_or_key_change_is_not_negative_evidence(self):
        for raw in (self.raw[:12]+bytes(4)+self.raw[12:], self.raw[:-1]+b"\1"):
            with self.assertRaises(ValueError):
                audit.validate_node(self.node, raw, self.h)

    def test_resource_must_not_be_replaced_by_similar_sibling(self):
        self.assertEqual(audit.classify_peers(self.x, [self.x, self.peer]), ("SAME_SPAN", ["2:main:2"]))
        self.assertEqual(audit.classify_peers(self.x, [dict(self.peer, end="61")]), ("DIFFERENT_SPAN", []))
        self.assertEqual(audit.classify_peers(dict(self.x, first="", end=""), [self.peer]),
                         ("UNRESOLVED_CLOCK", []))

    def test_unbound_whole_host_or_wrong_event_reopens_audit(self):
        for items in ([], [self.x], [dict(self.peer, role="secondary")], [dict(self.peer, event="other")],
                      [dict(self.peer, element="1")], [dict(self.peer, host="other")],
                      [dict(self.peer, source="x_add")]):
            with self.assertRaises(ValueError):
                audit.classify_peers(self.x, items)

    def test_pubroot_media_not_display_label(self):
        z = dict(movie_element_id=1, start_frame=0, end_frame_inclusive=61,
                 movie_media_reference="x_MR.dgm", authored_layer_reference="x_MF.dgm")
        resource = dict(z, movie_name=z["movie_media_reference"], movie_flag=0, time_remap_frame=0x7ffffff)
        with patch.object(audit.sc.mv, "parse_pubroot_movie_resource_tables") as table:
            table.return_value = [{"resources": [resource]}]
            audit.resources(b"", dict(version=15), [z])
            for change in (dict(movie_name="x_MF.dgm"), dict(movie_flag=1), dict(time_remap_frame=12),
                           dict(start_frame=1), dict(movie_element_id=2)):
                table.return_value = [{"resources": [dict(resource, **change)]}]
                with self.subTest(change=change), self.assertRaises(ValueError):
                    audit.resources(b"", dict(version=15), [z])


if __name__ == "__main__":
    unittest.main()
