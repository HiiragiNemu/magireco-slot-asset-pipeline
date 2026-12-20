import unittest

from tools.frida_runtime_probe import audit_native416_shared_bank_gate as audit


class SharedBankTests(unittest.TestCase):
    def test_require_both_slots_and_identical_resource(self):
        a = dict(request="2009", slot="32", sound="8806", ogg="demo", digest="hash",
                 nominal_ms="5654", join="ALIGNED_SHARED_PREFIX")
        b = dict(a, request="1918", slot="15", join="PREFIX_COLLISION_WRONG_SLOT")
        self.assertEqual(audit.project([b, a]), {"2009": ("1918", "demo", 5654, "hash")})
        for rows in ([a], [a, b, b], [a, dict(b, slot="32")], [a, dict(b, digest="other")]):
            with self.assertRaises(ValueError):
                audit.project(rows)
