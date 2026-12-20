import struct
import unittest

from tools.frida_runtime_probe import audit_native416_pending_equivalence as audit


class PendingEquivalenceTest(unittest.TestCase):
    def record(self, name="ac4904_021", role="primary", payload=b"\x80"):
        label = name.encode("ascii")+b"\0"
        data = audit.name_words(name)+bytes(12)+bytes([len(label)])+label+payload
        record = b"GDB\x03"+struct.pack("<I", len(data))+data
        row = dict(address="0x0", cut=name, scene=name, event=name, role=role, sha256=audit.sha(record))
        return record, row

    def test_only_mask_primary_label(self):
        record, row = self.record()
        self.assertEqual(record[8:16].hex(), "c56c506b0fb3046e")
        key = audit.cut_body(record, row)
        self.assertEqual(len(record), len(key))
        self.assertEqual(key, audit.cut_body(*self.record("ac4904_022")))
        self.assertNotEqual(key, audit.cut_body(*self.record(payload=b"\x81")))
        self.assertEqual(record, audit.cut_body(*self.record(role="secondary")))

    def test_header_and_source_guards(self):
        record, row = self.record()
        for pos in (0, 4, 8, 12, 28, 29, len(record)-2):
            changed = bytearray(record)
            changed[pos] ^= 1
            with self.assertRaises(ValueError):
                audit.cut_body(changed, dict(row, sha256=audit.sha(changed)))
        with self.assertRaises(ValueError):
            audit.cut_body(record[:-1]+b"!", row)
        with self.assertRaises(ValueError):
            audit.cut_body(record, dict(row, scene="other"))

    def test_companions_and_repeated_visits(self):
        s = dict(row="8", family="ac4904", cells="3", distinct_events="2",
                 assignments="0:ac4904_021|1:ac4904_021|5:ac4904_032")
        result = audit.contexts([s])
        self.assertEqual([x[0] for x in result["ac4904_021"]], ["8:0", "8:1"])
        self.assertEqual(result["ac4904_021"][0][1][-1], ("5", "ac4904_032"))
        with self.assertRaises(ValueError):
            audit.contexts([dict(s, assignments=s["assignments"].replace("1:", "0:"))])

    def test_controls_and_order_not_discarded(self):
        e = dict(event="e", family="f")
        control = dict(e, dispatcher="a", other_ctrl_hex="", render_allowed="False")
        ops = [dict(operation="PLAY"), dict(operation="STOP")]
        def key(c, commands):
            return audit.signature(e, c, [], [], [], [], commands, [])
        self.assertNotEqual(key(control, ops), key(dict(control, other_ctrl_hex="01"), ops))
        self.assertNotEqual(key(control, ops), key(control, ops[::-1]))
        self.assertNotEqual(key(control, ops), key(control, ops+ops))
