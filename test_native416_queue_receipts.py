import unittest

from tools.frida_runtime_probe import audit_native416_queue_receipts as q


class TestQueueReceipts(unittest.TestCase):
    def setUp(self):
        self.x = dict(sequence=1, csl_mng_pointer="m", request_table_entry_slot_index_u16=2,
                      active_slot_pointer="p", pending_enqueue_key="m.2", replaced_pending_csl_enqueue_id=None)
        self.y = dict(self.x, sequence=2, replaced_pending_csl_enqueue_id=10)

    def test_explicit_link_is_required(self):
        self.assertEqual(q.classify({10: self.x, 11: self.y}, {11: {}}), {10: 11})
        self.assertFalse(q.classify({10: self.x, 11: dict(self.x, sequence=2)}, {11: {}}))

    def test_no_overwrite_across_slots_or_journal_records(self):
        for args in [dict(sequence=1), dict(active_slot_pointer="else"), dict(csl_mng_pointer="b"),
                     dict(request_table_entry_slot_index_u16=1), dict(replaced_pending_csl_enqueue_id=12)]:
            with self.assertRaises(ValueError):
                q.classify({10: self.x, 11: dict(self.y, **args)}, {})
        for used in ({10: {}}, {30: {}}):
            with self.assertRaises(ValueError):
                q.classify({10: self.x, 11: self.y}, used)

    def test_id_namespaces(self):
        def scan(v):
            q.exclude_targets([v], {419}, {1005}, {111})
        scan(dict(request_id_i32=1005, sound_resource_id_i32=419))
        for v in [dict(derived_request_ids=[419]), dict(causal_sound_resource_id_i32=1005),
                  dict(sound=dict(final_sound_id_u16_at_0x02=111)),
                  dict(request=dict(reqdata_truncated=False,
                                    reqdata_rows=[dict(delay_time_i32_at_0x0c=0, own_id_u32_at_0x48=419)]))]:
            with self.assertRaises(ValueError):
                scan(v)

    def test_scene_window_is_not_proof(self):
        scenes = [dict(event_code_hex="a", sequence=4, source_unix_ms=100), dict(sequence=9)]
        req = dict(order_request_id_u32=765, order=dict(function_type_name="PLAY", player_channel_i32=2),
                   sequence=5, source_unix_ms=102, perform_invocation_id=1)
        start = dict(sequence=6, play_index_i32=3, sound=dict(final_sound_id_u16_at_0x02=6698), source_unix_ms=107)
        def run(*starts):
            return q.windows({}, scenes, {"a": "ac0908_001"}, {1: req}, starts, {2650: (621, 6698, 3)})
        row, = run(start)
        self.assertEqual(row["basis"], "WINDOW_ONLY")
        self.assertIsNone(row["device_sample"])
        for bad in ([start, start], [dict(start, sequence=9)],
                    [dict(start, causal_csl_enqueue_id=2, causal_perform_invocation_id=7)]):
            with self.assertRaises(ValueError):
                run(*bad)
