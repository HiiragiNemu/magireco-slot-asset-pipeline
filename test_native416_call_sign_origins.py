import unittest

from tools.frida_runtime_probe import audit_native416_call_sign_origins as signals


class SignalTest(unittest.TestCase):
    def test_header_and_frame(self):
        record = signals.stages.sel.signal_block("@MCB", 9).replace(b"@MCB", b"@CCE")
        self.assertEqual(signals.signal(record, 117, "@CCE", 10), 9)
        for pos, tag, duration in [(117, "@CBS", 10), (116, "@CCE", 10), (117, "@CCE", 9)]:
            with self.assertRaises(ValueError):
                signals.signal(record, pos, tag, duration)
        with self.assertRaises(ValueError):
            signals.signal(b"\0"+record[1:], 117, "@CCE", 10)

    def test_button_is_not_a_voice(self):
        row = dict(family="f", event="e", host="h", sha256="s", role="secondary", scene="test",
                   start="10", cut_offset="10", status="STRUCTURAL_KEY")
        key = dict(host="h", sha256="s", tag="@CBS")
        picture = dict(xy="[]", width="512", height="288", identity="p")
        effect = dict(event="e", bus="SE", slot="25", request="451", host="h", projected="16000",
                      nominal="16000", blocked="False", source_sha256="q")
        voice = dict(effect, bus="VOICE", slot="8", request="7834")
        args = row, key, [picture, picture]
        result = signals.prompt(*args, [voice, effect])
        self.assertEqual((result["prompt"], result["other_voice"]), ("", "7834:16000"))
        with self.assertRaises(ValueError):
            signals.prompt(*args, [dict(voice, slot="29", nominal="0"), effect])
        with self.assertRaises(ValueError):
            signals.prompt(*args, [dict(effect, blocked="True")])
