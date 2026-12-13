import unittest
from io import BytesIO

from tools.frida_runtime_probe import audit_native416_patch_presentation as patch


class PatchCoverageTests(unittest.TestCase):
    def test_exact_match_is_not_a_set_count(self):
        self.assertEqual(patch.run_length("AABC", "BCABC"), (3, 1, 2))
        self.assertEqual(patch.run_length("ab", "XYZ"), (0, None, None))
        data = {"ONE": "ababab", "TWO": "babab", "THREE": "xy"}
        row, = patch.intersections(data, {"ONE", "THREE"})
        self.assertEqual((row["shared_distinct"], row["run"]), (2, 5))
        self.assertFalse(row["both_in_review"])
        self.assertFalse(row["same_sequence"])

    def test_each_unordered_pair_once(self):
        data = {"c": "aa", "b": "aa", "a": "a"}
        records = patch.intersections(data, {"c", "b"})
        self.assertEqual(len(records), 3)
        self.assertEqual(sum(r["both_in_review"] and r["same_sequence"] for r in records), 1)

    def test_external_owner_does_not_imply_family_membership(self):
        x = dict(owner="owner", identity="id")
        elsewhere = [dict(family="other")]
        self.assertEqual(patch.classify(x, {}, elsewhere, {}, {}), "EXTERNAL_CALLER_ONLY")
        for sites in ([], [dict(family="owner")]):
            with self.assertRaises(ValueError):
                patch.classify(x, {}, sites, {}, {})
        with self.assertRaises(ValueError):
            patch.classify(x, {"id": x}, elsewhere, {}, {})

    def test_alias_requires_exact_source_and_conversion(self):
        x = dict(owner="self", identity="alias", raw_sha256="raw", mp4_sha256="mp4", frames="60")
        sites, aliases = [dict(family="self")], {"alias": "chosen"}
        self.assertEqual(patch.classify(x, {"chosen": x}, sites, {}, aliases), "SAME_MEDIA_SEPARATE_CALL")
        for field in ("raw_sha256", "mp4_sha256", "frames"):
            peer = dict(x, **{field: "different"})
            with self.assertRaises(ValueError):
                patch.classify(x, {"chosen": peer}, sites, {}, aliases)

    def test_direct_reference_in_held_set_fails(self):
        x = dict(owner="a", identity="b")
        with self.assertRaises(ValueError):
            patch.classify(x, {}, [dict(family="a")], {"b": {"reason": "held"}}, {})

    def test_raw_reader_preserves_boundaries(self):
        n = patch.legacy.Y*3//2
        f = BytesIO(bytes(n)+bytes([9])*n+bytes(2))
        self.assertEqual(patch.read_frames(f, 1).shape, (1, n))
        self.assertEqual(int(patch.read_frames(f, 1).min()), 9)
        with self.assertRaises(ValueError):
            patch.read_frames(f, 1)


if __name__ == "__main__":
    unittest.main()
