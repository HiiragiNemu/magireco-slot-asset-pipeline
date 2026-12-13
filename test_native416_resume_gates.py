import struct
import unittest

from tools.frida_runtime_probe import audit_native416_resume_gates as audit


def resource_group():
    a, b, kind, name, label = audit.RESOURCE
    raw = bytearray(208)
    raw[16:20] = b"GD\x00\x01"
    raw[28:32] = b"GDB\0"
    struct.pack_into("<III", raw, 32, 164, 0, 35)
    struct.pack_into("<I", raw, 160, 1)
    raw[200:204] = b"GDB\1"
    raw += bytes.fromhex(a+b)+bytes([kind])
    for value in (name, label):
        raw += bytes([len(value)+1])+value.encode()+b"\0"
        raw += b"\0"*(-len(raw) % 4)
    struct.pack_into("<I", raw, 204, len(raw)-208)
    raw += b"GDB\2"
    return bytes(raw)


class ResumeTests(unittest.TestCase):
    def test_detached_effect_rolls_after_first_pass(self):
        self.assertEqual([audit.requested(k, None) for k in (0, 59, 60, 259, 260, 459, 460)],
                         [0, 59, 60, 259, 60, 259, 60])

    def test_resume_only_from_observed_predecessor(self):
        self.assertEqual([audit.requested(k, 259) for k in (0, 199, 200, 259, 260, 459, 460)],
                         [60, 259, 60, 119, 120, 119, 120])
        self.assertEqual(audit.requested(0, 258), 259)
        self.assertEqual(audit.requested(0, 0), 1)
        self.assertEqual(audit.requested(1, 258), 60)
        for prev in [-1, 260, True, 1.5, "259"]:
            with self.assertRaisesRegex(ValueError, "clock domain"):
                audit.requested(0, prev)
        with self.assertRaisesRegex(ValueError, "clock domain"):
            audit.requested(-1, 259)

    def test_index_and_both_hashes_are_not_inferred_from_a_name(self):
        data = resource_group()
        self.assertEqual(audit.read_singles(data, 1), [audit.RESOURCE])
        for offset in [28, 40, 160, 164, 200, 204, 208, 216, 224]:
            raw = bytearray(data)
            raw[offset] ^= 1
            with self.assertRaises(ValueError):
                audit.read_singles(bytes(raw), 1)
        with self.assertRaises(ValueError):
            audit.read_singles(data[:-4], 1)

    def test_match_requires_every_parent_by_type_and_hash_not_just_the_asset(self):
        def node(title, typ, a, b, children):
            return dict(name=title, type=typ, hash_low=a, hash_high=b, children=children)

        host = node(audit.HOST+".z2d", 20, 1341738741, 3912292969, [])
        host.update(motion_count=1, motions=[dict(is_z2d_motion=True)])
        layer = node("2DLayer", 8, 3730981313, 4199595419, [host])
        priority = node("通常画面", 38, 111, 222, [layer])
        runtime = dict(scenes=[dict(name="scene", cuts=[dict(nodes=[priority])])],
                       layers=[None]*5+[dict(index=5, hash_low=111, hash_high=222, active=0, speed=1)])
        self.assertEqual(audit.hierarchy(runtime, "scene")[1], 0)
        for item in (host, priority, layer):
            for key in ("type", "hash_low", "hash_high"):
                item[key] += 1
                with self.assertRaisesRegex(ValueError, "ancestor"):
                    audit.hierarchy(runtime, "scene")
                item[key] -= 1
        priority["children"].append(layer)
        with self.assertRaisesRegex(ValueError, "ancestor"):
            audit.hierarchy(runtime, "scene")
