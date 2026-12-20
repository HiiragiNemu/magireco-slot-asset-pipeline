import unittest

from tools.frida_runtime_probe import audit_native416_prompt_devices as d


class DeviceTests(unittest.TestCase):
    def test_caption_host_not_request_delay(self):
        x = dict(host="cap", bus="VOICE", start_sample="80000", request="8244", parent="8244")
        self.assertEqual(d.request_delay(x), 0)
        self.assertEqual(d.request_delay(dict(host="", bus="SE", start_sample="46944", parent="804")), 978)
        for k, v in (("start_sample", "79999"), ("host", ""), ("parent", "804")):
            with self.assertRaises(ValueError):
                d.request_delay(dict(x, **{k: v}))

    def test_device_class(self):
        item = dict(field8=128, field16=65537, field40=256, field0=15, column="4",
                    field24=81, event="button", row=1, address="test")
        z = d.lamp(item)
        self.assertFalse(z["sound_clock"])
        self.assertTrue(z["skip_at_reset"])
        self.assertFalse(z["ordinary_at_reset"])
        clear = dict(item, field8=256, column="7", field24=0, field0=0)
        self.assertEqual(d.lamp(clear)["kind"], "CLEAR_LAMP_INDEX")
        for k, v in (("field8", 1), ("field16", 4), ("field24", 81), ("column", "4")):
            with self.assertRaises(ValueError):
                d.lamp(dict(clear, **{k: v}))

    def test_overlap_not_stop(self):
        self.assertEqual(d.classify(29, {8, 29}, "STOP_MASK"), "POTENTIAL_MASK")
        self.assertEqual(d.classify(29, {29}, "PLAY"), "POTENTIAL_SAME_SLOT")
        self.assertEqual(d.classify(27, {8, 29}, "STOP_MASK"), "DISJOINT")
        with self.assertRaises(ValueError):
            d.classify(0, {29}, "PLAY")
