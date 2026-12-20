import unittest

from tools.frida_runtime_probe import audit_native416_empty_voice_keys as audit


class VoiceKeyTests(unittest.TestCase):
    def setUp(self):
        self.empty = dict(keys=0, slot="", first="", last="")
        self.used = dict(keys=1, slot=10, first=5, last=34)

    def test_declaration_is_not_key(self):
        self.assertEqual(audit.bind(self.empty, 10, {11}, {11}, None), "NO_SELECTION_ON_FRESH_LOAD")
        for bad in (dict(self.empty, first=0), dict(self.empty, slot=10), self.used):
            with self.assertRaises(ValueError):
                audit.bind(bad, 10, {11}, {11}, None)

    def test_disagreeing_header_blocks_exclusion(self):
        for all_ids, fixed in [({10, 11}, {11}), ({11}, {10, 11}), ({10}, {10})]:
            with self.assertRaises(ValueError):
                audit.bind(self.empty, 10, all_ids, fixed, None)

    def test_foreign_parent_or_wrong_time(self):
        self.assertEqual(audit.bind(self.used, 10, {10}, {10}, 5), "SEPARATE_KEYED_VISIT")
        for slot, frame in [(11, 5), (10, 0), (10, 6), (10, None)]:
            with self.assertRaises(ValueError):
                audit.bind(self.used, slot, {10, 11}, {10, 11}, frame)

    def test_no_inheritance_from_one_recording(self):
        self.assertEqual(audit.snapshot({}, "ac4911_003", {"family": "ac4911"}, "host", None),
                         "NO_PAIR_IN_SNAPSHOT")
