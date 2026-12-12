import unittest
import numpy as np

from tools.frida_runtime_probe import audit_ac1103_device_comparison as audit


class DeviceComparisonTests(unittest.TestCase):
    def test_only_pre_logo_phase_and_no_ambiguous_anchor(self):
        t = np.arange(240, dtype=int)*1500
        scores = np.zeros((240, 250), "f")
        scores[np.arange(len(t)), np.arange(len(t))//2] = .95
        predicted, result = audit.anchor(t, scores, 100)
        self.assertEqual(result["anchors"], 182)
        self.assertLess(result["last_fitted_index"], 190)
        self.assertEqual(result["p95_ms"], 8.333)
        self.assertEqual(predicted[100], 50)
        scores[:, 180] = .949
        with self.assertRaisesRegex(ValueError, "weak"):
            audit.anchor(t, scores, 100)

    def test_clock_discontinuity_refused(self):
        t = np.arange(240, dtype=int)*1500
        t[80:] += 9000
        scores = np.zeros((240, 250), "f")
        scores[np.arange(len(t)), np.arange(len(t))//2] = .99
        with self.assertRaisesRegex(ValueError, "clock"):
            audit.anchor(t, scores, 100)

    def test_host_pair_is_not_a_name_only_match(self):
        table = {"A": dict(layers="0")}
        header = {"A": bytes(256)}
        load = dict(kind="forced_direction_load_resource", filename="A.z2d", resource_root="cap",
                    forced_event_relative_ms=4)
        make = dict(kind="forced_z2d_make", player="p", data_head={"hex": "00"*256})
        result = dict(kind="forced_z2d_make_result", player="p", return_u32=1, forced_event_relative_ms=6)
        logs = [load, make, result, make, result]
        names, players = audit.bind_hosts(logs, table, header)
        self.assertEqual(names["A"]["results"], [6, 6])
        self.assertEqual(players, {"p": "A"})
        for bad in [logs[:-1], logs[:3], [dict(load, resource_root="2D")]+logs[1:],
                    logs[:4]+[dict(result, player="q")], logs[:4]+[dict(result, return_u32=0)],
                    [load, dict(make, data_head={"hex": "01"*256})]+logs[2:]]:
            with self.assertRaises(ValueError):
                audit.bind_hosts(bad, table, header)

    def test_luma_excludes_bottom_strip(self):
        x = np.arange(58*104, dtype="u1").reshape(1, 58, 104)
        y = x.copy()
        y[:, 45:] = 17
        np.testing.assert_array_equal(audit.norm(x), audit.norm(y))
        self.assertFalse(audit.norm(np.zeros_like(x)).any())


if __name__ == "__main__":
    unittest.main()
