import unittest
from tools.frida_runtime_probe import audit_native416_direct_leaf_gate as audit


class ReplayTests(unittest.TestCase):
    def test_incomplete_or_conflicting_projection(self):
        with self.assertRaisesRegex(ValueError, "stale"):
            audit.project([])
        c = dict(event="ac4920_007", mapping="WRONG", delay_ms="0", key="#f7VDh72",
                 leaf="2009", samples="271425", delta_samples="33", bus="SE",
                 ogg="leaf.ogg", sha256="F"*64)
        with self.assertRaisesRegex(ValueError, "leaf projection"):
            audit.project([c, dict(c, sha256="0"*64)])
        with self.assertRaisesRegex(ValueError, "leaf projection"):
            audit.project([dict(c, delta_samples="34")])

    def test_controls_preserve_coincident_occurrences(self):
        row = dict(primary_animation="test", ogg_name="test.ogg", leaf_request_id="42",
                   start_ms="42", duration_ms="81", ogg_path="obsolete")
        entries = audit.by_event([row, row])["test"]
        items = audit.materialize(audit.Path("source"), entries)
        self.assertEqual(len(items), 2)
        self.assertEqual(audit.Path(items[0]["path"]), audit.Path("source/test.ogg"))
