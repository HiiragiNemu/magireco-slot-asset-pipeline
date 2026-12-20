from collections import Counter
import unittest

from tools.frida_runtime_probe import audit_native416_news_source_coverage as audit


class NewsSourceCoverage(unittest.TestCase):
    def test_equal_bodies_can_have_different_border(self):
        keys = {"b": ["x", "y"], "patch:1508": ["blue", "blue2"], "patch:1509": ["red"]}
        seq = [("b", 0), ("b", 1)]
        def pair(f, at):
            return audit.source_key(keys, seq, f, 1, at)
        self.assertEqual(len({pair("patch:1508", 0), pair("patch:1508", 1),
                              pair("patch:1509", 0), pair("", None)}), 4)
        for k in (-1, 2):
            with self.assertRaises(ValueError):
                pair("patch:1508", k)

    def test_absence_vs_repeated_media(self):
        keys = {"a": ["x", "y"], "b": ["y", "z"], "patch:1508": ["f"]}
        table = audit.coverage(keys, Counter(["x", "y"]), Counter(["x", "y", "z"]), {"x"})
        self.assertEqual([x["status"] for x in table],
                         ["PRESENT"]*3+["RECOVER_ON_INTEGER_GRID", "OUTSIDE_EXISTING_EDIT"])
        self.assertEqual(len(audit.distinct(keys, False)), 3)
        self.assertEqual(len(audit.distinct(keys, True)), 1)

    def test_hold_policy_not_guessed(self):
        with self.assertRaises(ValueError):
            audit.clip_list(dict(video_extension_policy="loop"), [], {}, {}, {})


if __name__ == "__main__":
    unittest.main()
