import unittest
from collections import defaultdict

from tools.frida_runtime_probe import audit_native416_pending_source_matrix as mod


class PendingSourceMatrix(unittest.TestCase):
    def test_selectors_are_not_an_inferred_cut_list(self):
        slots = defaultdict(dict)
        mod.selection(slots, dict(event="b", routes="1:4|1:7|2:7"))
        self.assertEqual(slots[1], {4: "b", 7: "b"})
        with self.assertRaisesRegex(ValueError, "selector"):
            mod.selection(slots, dict(event="c", routes="1:4"))

    def test_no_substitution_by_hash_or_name(self):
        site = dict(width="416", height="232", source="a", source_frames="40", identity="one")
        with self.assertRaisesRegex(ValueError, "source drift"):
            mod.native(site, {"one": dict(name="b", frames="40")})
        self.assertFalse(mod.native(dict(site, height="120"), {}))

    def test_imported_material_does_not_close_an_event(self):
        src = dict(owner="f", identity="a", name="v", frames="1", visual_sha256="X",
                   mp4_sha256="Y", disposition="trace")
        result = mod.variant(src, [dict(event="b1", family="b")], dict(collection="a"), {"b"})
        self.assertEqual(result["borrowed_by"], "b")
        self.assertFalse(result["owner_in_scope"])
        self.assertFalse(result["full_event_covered"])

    def test_unseen_source_is_not_labeled_unused(self):
        src = dict(owner="f", identity="a", name="v", frames="1", visual_sha256="X",
                   mp4_sha256="Y", disposition="trace")
        self.assertEqual(mod.variant(src, [], None, {"f"})["status"], "NO_416_SITE_IN_PENDING_SET")
