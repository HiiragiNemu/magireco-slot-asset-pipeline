import unittest

from tools.frida_runtime_probe import audit_native416_review_direct_sound as sound


class DirectWitnessTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(bus="SE", sha256="h", group="4", parent="464", leaf="419",
                        command="2", delay_ms="710", order="1", sound="1005")

    def test_edit_can_use_parent_or_leaf_but_not_sound_id(self):
        for req in ("419", "464"):
            self.assertEqual(sound.witness("4", ["a"], req, "h", {"a": [self.row]}), [self.row])
        for group, req, digest in (("4", "1005", "h"), ("8", "464", "h"), ("4", "419", "x")):
            with self.assertRaises(ValueError):
                sound.witness(group, ["a"], req, digest, {"a": [self.row]})

    def test_same_mix_needs_separate_evidence_for_both_sites(self):
        rows = {"a": [self.row], "b": [self.row]}
        self.assertEqual(len(sound.witness("4", ["a", "b"], "419", "h", rows)), 2)
        for other in ([], [self.row, self.row], [dict(self.row, bus="BGM")],
                      [dict(self.row, delay_ms="719")], [dict(self.row, parent="465")]):
            with self.assertRaises(ValueError):
                sound.witness("4", ["a", "b"], "419", "h", dict(rows, b=other))

    def test_control_and_order_are_part_of_direct_signature(self):
        a = dict.fromkeys(sound.FIELDS, "")
        a.update(sound_order="0", command_index="0", raw_opcode="0x1")
        b = dict(a, command_index="1", raw_opcode="0x2")
        self.assertNotEqual(sound.signatures([a]), sound.signatures([a, b]))
        self.assertNotEqual(sound.signatures([a]), sound.signatures([dict(a, ref20="1")]))
        for frames in ([a, a], [b, a]):
            with self.assertRaises(ValueError):
                sound.signatures(frames)
