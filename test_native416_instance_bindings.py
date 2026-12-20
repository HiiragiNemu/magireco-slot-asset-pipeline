import struct
import unittest

from tools.frida_runtime_probe import audit_native416_instance_bindings as a


class InstanceBindingTests(unittest.TestCase):
    def test_typed_suffix_sites_only(self):
        def node(name, kind=20):
            return struct.pack("<IB", kind, len(name)+1)+name.encode()+b"\0"
        data = node("a.z2d")+node("x.z2d_copy")+node("y.z2d1")
        self.assertEqual(list(a.instances(data)), [(11, "x.z2d_copy", "_copy"), (27, "y.z2d1", "1")])
        for bad in (node("x.z2d2"), node("x.z2d1", kind=1), b"x.z2d_copy\0"):
            with self.assertRaises(ValueError):
                list(a.instances(bad))

    def test_slot_must_bind_both_lists_and_exact_resource(self):
        for tag in ("1", "_copy"):
            name = "test.z2d"+tag
            self.assertEqual(a.resolve(name, tag, 1, {1}, {1}, ["z", "test"], b""), "test")
            for changed in (({1}, {1}, ["test", "z"]), ({1}, set(), ["z", "test"]), (set(), {1}, ["z", "test"])):
                with self.assertRaises(ValueError):
                    a.resolve(name, tag, 1, *changed, b"")

    def test_set_is_not_a_movie(self):
        label = "ac7211_sub_taiki_wht.z2dSet"
        payload = bytes(16)+bytes([len(label)+1])+label.encode()+b"\0"
        self.assertIsNone(a.resolve(label, "Set", 44, {44}, set(), [""]*44, payload))
        with self.assertRaises(ValueError):
            a.resolve(label, "Set", 44, {44}, {44}, [""]*44, payload)

    def test_declared_table_rejects_gap(self):
        name = b"lp.z2d\0"
        blob = bytes(16)+bytes([11, len(name)])+name+bytes(3)+b"\x032D\0"
        def check(data):
            group = b"GDB\x01"+struct.pack("<I", len(data))+data
            return a.declared(group, dict(offset=0, total_size=len(group), sha256=a.sha(group)))
        self.assertEqual(check(blob), (["lp"], b""))
        with self.assertRaises(ValueError):
            check(b"gap"+blob)
