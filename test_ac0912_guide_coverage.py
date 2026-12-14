import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_ac0912_guide_coverage as a


class GuideCoverageTests(unittest.TestCase):
    def test_slot_eight_references_same_entry(self):
        for suffix in ({}, {5: "button", 7: "counter"}):
            plain = {1: "panel", 2: "wheel", 4: "outcome", **suffix}
            alt = {0: "push", 2: "wheel", 4: "outcome", 8: "panel", **suffix}
            a.pair(plain, alt, "push")
            for i in alt:
                with self.assertRaises(ValueError):
                    a.pair(plain, {**alt, i: "unexpected"}, "push")

    def test_no_orphan_bonus(self):
        for broken in ({1: "a", 2: "b", 4: "c", 5: "d"}, {1: "a", 2: "b", 4: "c", 7: "d"}):
            with self.assertRaises(ValueError):
                a.pair(broken, {}, "push")

    def test_distinct_panels_must_not_collapse_by_title(self):
        info = {"a": dict(panel="S_01"), "b": dict(panel="S_01", wheel_host="wheel_01"),
                "c": dict(panel="S_02", wheel_host="wheel_02")}
        with self.assertRaisesRegex(ValueError, "predecessor"):
            a.attach([dict(entry="a", wheel="b", result="c")], info)

    def test_no_global_relaxation_of_host_count(self):
        for name, n, layout in (("ac0906_003", 200, ((5, 4), (35, 0), (47, 0))),
                                ("ac0912_003", 199, ((5, 4), (35, 0), (47, 0))),
                                ("ac0912_003", 200, ((5, 4), (35, 0), (47, 1)))):
            with self.assertRaisesRegex(ValueError, "unbound guide layout"):
                a.proj.hierarchy(b"", name, n, {}, {}, layout=layout, guide=True)

    def test_control_is_not_a_sound(self):
        record = dict(smz_media="", request_id="77", reqdata_ref_id_a="77", reqdata_ref_id_b="4294967295",
                      reqdata_index="0", reqdata_count="1", marker_count="0", fade_extra_hex="", ducking_extra_hex="")
        for i, x in enumerate([285212672, 0, 1073741826, 0, 0, 0]+[16777472]*4):
            record[f"u32_{i:02}"] = x
        a.control(record, "77", 1, True)
        for change in (dict(smz_media="x"), dict(u32_03=1), dict(marker_count="1"), dict(reqdata_ref_id_a="76")):
            with self.assertRaises(ValueError):
                a.control(dict(record, **change), "77", 1, True)

    @staticmethod
    def cue(key, bus, start, host=""):
        return a.cue("e", "803", key, 1, bus, "code", start,
                     dict(path="x", sha256="z", samples_48000=2400), host)

    def test_win_effect_is_not_a_jingle(self):
        self.assertEqual(self.cue("424", "SE", 46608)["action"], "INCLUDE")
        for k in ("226", "227", "228"):
            self.assertEqual(self.cue(k, "BGM", 144000)["action"], "EXCLUDE_BGM")
            with self.assertRaises(ValueError):
                self.cue(k, "SE", 144000)
        with self.assertRaises(ValueError):
            self.cue("424", "BGM", 0)

    def test_parent_clock_and_bus(self):
        self.assertEqual(self.cue("8245", "VOICE", 80000, "cap")["clock"], "parent_frame")
        for args in (("8245", "VOICE", 80000), ("8245", "VOICE", 79999, "cap"),
                     ("796", "unknown", 0), ("793", "SE", 0, "cap")):
            with self.assertRaises(ValueError):
                self.cue(*args)

    def test_same_recording_another_delay_must_be_audited(self):
        row = self.cue("796", "SE", 16800)
        with patch.object(a.history, "link", return_value="z"), patch.object(
                a.ogg, "exact", return_value=np.ones((2400, 2), np.float32)):
            with self.assertRaisesRegex(ValueError, "multiple timings"):
                a.sound_check({}, [row, dict(row, start_sample=16801)])
