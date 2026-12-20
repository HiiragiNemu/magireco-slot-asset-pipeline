"""Guard the distinction between an unrelated STOP and an attributed call."""
import unittest
from tools.frida_runtime_probe import audit_ac0912_counter_receipts as m


class Receipts(unittest.TestCase):
    def test_require_complete_evidence(self):
        for sequence in ([], [{"kind": "sound_logic_player_perform_request"}]):
            with self.assertRaisesRegex(ValueError, "receipt shape"):
                m.stop_group(sequence)

    def test_stop_not_voice_or_mask(self):
        row = dict(function_type_name="STOP", function_type_u32_at_0x50=2, player_channel_i32=9,
                   raw_u32_at_0x28=100)
        m.stop_identity(row)
        for key, value in (("function_type_name", "PLAY"), ("player_channel_i32", 10),
                           ("raw_u32_at_0x28", 104)):
            with self.assertRaisesRegex(ValueError, "wrong stop"):
                m.stop_identity({**row, key: value})

    def test_new_voice_evidence_is_not_negative(self):
        for field in ("request_id_i32", "order_request_id_u32", "causal_perform_order_request_id_u32"):
            with self.assertRaisesRegex(ValueError, "target evidence"):
                m.journal.exclude_targets([{field: 8295}], {8295}, set(), set())
        with self.assertRaisesRegex(ValueError, "target evidence"):
            m.journal.exclude_targets([dict(sound=dict(final_sound_id_u16_at_0x02=6693))], set(), set(), {6693})
