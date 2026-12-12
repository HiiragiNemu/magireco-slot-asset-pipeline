from collections import defaultdict
import struct
import unittest

from tools.frida_runtime_probe import audit_native416_archive_index as a


class ArchiveIndexTests(unittest.TestCase):
    def test_sentinel_cells_and_actual_event_info_indices(self):
        row = dict(kind="0", row_index="0", selector_raw="1", event_info_index="1",
                   code_ascii_le="12345678", base_name="g", scene_name="cut")
        records = [("\0"*8, "", ""), ("12345678", "g", "cut")]
        def parse(routes, values):
            return a.check_cells(routes, records, {0: (1, 2, struct.pack("<HH", *values))})
        self.assertEqual(["g"], parse([row], [0, 1]))
        # Skipping a nonzero cell is incorrect even when it repeats the same event.
        for rows, cells in (([row], [1, 1]), ([row, row], [0, 1]), ([row], [1, 0]),
                            ([dict(row, scene_name="other")], [0, 1]),
                            ([dict(row, selector_raw="-1")], [0, 1]),
                            ([dict(row, event_info_index="0")], [0, 1])):
            with self.subTest(rows=rows, cells=cells), self.assertRaises(ValueError):
                parse(rows, cells)

    def test_keep_cut_slot_but_relabel_the_physical_declaration(self):
        x = dict(identity="patch:1", name="x", owner="b", hosts='["host"]',
                 type3='["0:scene"]', declared_by='["a"]')
        out, = a.source_rows([x], {"host": {0}}, {"host": {"0:scene"}}, ["a", "b"], ["b", "a", "project"])
        self.assertEqual((out["declared_by"], out["physical_slots"], out["changed"]), ('["b"]', "[0]", True))
        with self.assertRaisesRegex(ValueError, "provenance"):
            a.source_rows([x], defaultdict(set), {"host": {"0:scene"}}, ["a", "b"], ["b", "a", "project"])

    def test_recovery_needs_exact_key_group_and_scene(self):
        row = dict(family="b", scene="shared", event_key="12345678", kind=1)
        now = dict(row, startup=1, archive=0)
        self.assertEqual(([now], []), a.recover([row], [], [now]))
        for v in (dict(now, family="a"), dict(now, scene="other"), dict(now, event_key="87654321"),
                  dict(now, archive=1)):
            with self.assertRaises(ValueError):
                a.recover([row], [], [v])

    def test_multiplicity_and_frame_identity(self):
        old = dict(event_key="key", scene="s", byte_position="0x2", cut_sha256="old",
                   incomplete_event="True", host="h", first="12", end="92")
        new = dict(old, byte_position="0x9", cut_sha256="new", first=12)
        self.assertEqual(len(a.compare_external([old, old], [new, new])), 2)
        for changed in ([new], [new, dict(new, first=13)], [new, dict(new, host="other")]):
            with self.assertRaisesRegex(ValueError, "timeline"):
                a.compare_external([old, old], changed)

    def test_local_byte_address_and_layer_order_independent_multiset(self):
        base = dict(family="b", scene="s", cut="c", host="h", identity="main:0", first=0, end=1,
                    blend=0, opacity=1, status="STRUCTURAL_KEY")
        prev = dict(base, address="0x10", source_frames="1", layout_frames="1")
        new = dict(base, byte_position="0x10", frames_source=1, layout=1)
        a.compare_local([prev], [new])
        for altered in ([dict(new, byte_position="0x11")], [new, new], [dict(new, opacity=0)]):
            with self.assertRaisesRegex(ValueError, "placement"):
                a.compare_local([prev], altered)


if __name__ == "__main__":
    unittest.main()
