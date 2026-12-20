import struct
import unittest

from tools.frida_runtime_probe import audit_ac0912_counter_roots as roots


def entry(dynamic=False):
    return dict(leaves=[dict(dynamic=True)] if dynamic else [], callback="")


class RootAudit(unittest.TestCase):
    def test_explicit_empty_is_not_omission(self):
        self.assertEqual(roots.classify(None), "UNLISTED")
        self.assertEqual(roots.classify(entry()), "EMPTY_ROOT")
        self.assertEqual(roots.classify(dict(entry(), callback="@CCE")), "OTHER_ROOT")

    def test_counter_first_and_triple(self):
        scenes = {0: {5: entry(True)}, 1: {47: entry()}}
        row, = roots.parent_changes({"test": scenes})
        self.assertEqual((row["same_layer"], row["order"]), ("UNLISTED", "AFTER"))
        scenes = {0: {27: entry()}, 1: {27: entry(True)}, 2: {47: entry()}}
        a, b = roots.parent_changes({"test": scenes})
        self.assertEqual((a["same_layer"], b["same_layer"]), ("EMPTY_ROOT", "UNLISTED"))

    def test_no_missing_or_multiple_sites(self):
        with self.assertRaises(ValueError):
            roots.parent_changes({"test": {1: {}}})
        with self.assertRaises(ValueError):
            roots.parent_changes({"test": {0: {5: entry(True), 16: entry(True)}}})

    def test_empty_vector_allowed_but_no_negative_alias(self):
        make = lambda v: roots.nodes.Reader(struct.pack(f"<{len(v)}i", *v), 0)
        self.assertEqual(roots.vector(make([0])), set())
        for data in ([1, -1], [2, 7, 7], [33]):
            with self.assertRaises(ValueError):
                roots.vector(make(data))
