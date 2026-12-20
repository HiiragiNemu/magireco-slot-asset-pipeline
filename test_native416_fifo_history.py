import unittest

from tools.frida_runtime_probe import audit_native416_fifo_history as audit


class TestFifoHistory(unittest.TestCase):
    def test_event_id_is_a_little_endian_key(self):
        self.assertEqual(audit.event_code("SJ5sjB0d"), "0x6430426a73354a53")
        with self.assertRaises(ValueError):
            audit.event_code("ac0911_013")

    def test_zero_padded_labels_and_unsupported_names(self):
        self.assertEqual([audit.audio_id(x) for x in ["0552 CZ", "1005_結果", "551"]], [552, 1005, 551])
        for bad in ("XX1005", "1005a", "-3"):
            with self.assertRaises(ValueError):
                audit.audio_id(bad)

    def test_rejects_repeated_or_misattributed_calls(self):
        source = dict(forced_event_code="xx", forced_event_label="one", forced_event_request_id=5, unix_ms=1000)
        call = dict(source, thread_id=2, forced_event_relative_ms=15, unix_ms=1015, address="A",
                    code_name="1005_結果", arg2_i32=0, arg3_i32=0)
        cmd = dict(operation="PLAY", event="one", delay_ms="710", request="464", ref20="419",
                   sound_id="1005", command_index="2", bus="SE")
        item, = audit.link_calls([(42, call)], [cmd], source, "A")
        self.assertTrue(all(item[k] is None for k in ("started", "accepted", "audible")))
        for key, value in (("address", "B"), ("unix_ms", 1017), ("code_name", "1006"),
                           ("forced_event_code", "yy"), ("forced_event_request_id", 6)):
            with self.assertRaises(ValueError):
                audit.link_calls([(42, {**call, key: value})], [cmd], source, "A")
        with self.assertRaises(ValueError):
            audit.link_calls([(42, call), (43, call)], [cmd], source, "A")

    def test_held_cat_never_inherits_archived_status(self):
        z = dict(family="ac1101", event="ac1101_012", slot="4", tick="0", kind="STOP_BEFORE_PLAY",
                 status="FIRST_WATCH")
        result, = audit.scope_rows([z], {"ac1101": {"status": "HOLD"}})
        self.assertEqual(result["current_status"], "HOLD")
        self.assertFalse(result["approved"])
        with self.assertRaises(ValueError):
            audit.scope_rows([z], {"ac1101": {"status": "QUARANTINED"}})
