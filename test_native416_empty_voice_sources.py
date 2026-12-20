import struct
import unittest

from tools.frida_runtime_probe import audit_native416_empty_voice_sources as sources


class Sources(unittest.TestCase):
    def setUp(self):
        self.target = dict(request="9", sound_id=91, ogg="target.ogg")
        self.base = dict(request="5", ref20="6", ref21="4294967295", sound_id="910", ogg="other.ogg")

    def test_exact_or_alternate_reference(self):
        self.assertFalse(sources.matches(self.base, self.target))
        for key, value in (("request", "9"), ("ref20", "9"), ("ref21", "9"),
                           ("sound_id", "91"), ("ogg", "target.ogg")):
            self.assertTrue(sources.matches(dict(self.base, **{key: value}), self.target))

    def test_media_is_fixed_width_not_a_prefix(self):
        data = b"A"*28+b".smz"
        self.assertEqual(sources.media([0]*10+list(struct.unpack("<8I", data))+[0]*6), data)
        with self.assertRaises(ValueError):
            sources.media([0]*23)

    def test_no_root_commands_not_silence(self):
        site = dict(event="test", request="9", state="NO_SELECTION_ON_FRESH_LOAD", host="c", local_first="")
        events = {"test": dict(sound_count="0", requests="", event_sha256="hash")}
        hooks = [dict(event="test", request="9", host="c", predicted_frame=""),
                 dict(event="test", request="10", host="d", predicted_frame=0)]
        result = sources.describe(site, events, [], hooks)
        self.assertEqual(result["other_children"], "10:0")
        self.assertFalse(result["infer_silence"] or result["substitute"] or result["render"])
        events["test"].update(sound_count="1", requests="7")
        with self.assertRaises(ValueError):
            sources.describe(site, events, [], hooks)
