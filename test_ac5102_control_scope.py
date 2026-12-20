import unittest

from tools.frida_runtime_probe import audit_ac5102_control_scope as s


class ControlScopeTests(unittest.TestCase):
    def test_request_seven_not_necessarily_control(self):
        row = {0: "intro", 2: "prep", 4: "body"}
        self.assertEqual(s.switch(row, 4), ("SAME_INDEX", "body"))
        self.assertEqual(s.switch(row, 2), ("ACTION", "body"))
        self.assertEqual(s.switch({**row, 7: "stop"}, 2), ("CONTROL", "stop"))
        with self.assertRaises(ValueError):
            s.switch({0: "a", 4: "b"}, 2)

    def test_high_word_and_event_key_required(self):
        event = dict(event="e", event_key="code", sound_count="1", requests="73", stop_without_play="True")
        fields = dict(event="e", event_key="code", operation="STOP_MASK", sound_order="0")
        cmd = dict(fields, command_index="0", request="73", raw_w0="0x3f8", raw_w1="1", delay_ms="0")
        spec = dict(fields, command="0", parent="73", mask="0x1000003f8", slots="4|5|6|7|8|9|10|33")
        slots = s.identify(cmd, spec, event)
        self.assertIn(33, slots)
        self.assertNotIn(3, slots)
        self.assertNotIn(29, slots)
        for k, v in (("raw_w1", "0"), ("event_key", "different"), ("delay_ms", "1")):
            with self.assertRaises(ValueError):
                s.identify(dict(cmd, **{k: v}), spec, event)
