import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac1103_resume_control as audit


def setup():
    sequence, calls, events = [], [], []
    for i, label in enumerate(("ac1103_011", "ac1103_013"), 1):
        code = hex(i)
        events.append(dict(event=label, code=code))
        sequence.append(dict(label=label, code=code))
        info = dict(forced_event_label=label, forced_event_code=code, forced_event_request_id=i)
        calls.append(dict(**info, kind="forced_event_context_started", unix_ms=100*i))
        calls.append(dict(**info, kind="scene_request_executed", unix_ms=100*i+5,
                          forced_event_relative_ms=5, request=dict(label=label, code_hex=code,
                          id=i, queued_unix_ms=100*i-2)))
    calls.append(dict(**info, kind="forced_direction_load_resource", filename=audit.gates.HOST+".z2d"))
    return sequence, calls, events, dict(row="30", events="ac1103_012|ac1103_013")


class NegativeControlTests(unittest.TestCase):
    def test_label_range_is_not_an_observed_handoff(self):
        data = setup()
        result = audit.context(*data)
        self.assertFalse(result["sampled_handoff"])
        self.assertEqual([x["event"] for x in result["observed"]], ["ac1103_011", "ac1103_013"])
        data[1].append(dict(forced_event_label="ac1103_012"))
        with self.assertRaisesRegex(ValueError, "not a detached"):
            audit.context(*data)

    def test_changed_effect_or_event_is_rejected(self):
        data = setup()
        data[1].append(dict(data[1][-1], forced_event_label="ac1103_011"))
        with self.assertRaisesRegex(ValueError, "not a detached"):
            audit.context(*data)
        data = setup()
        data[1][3]["request"]["code_hex"] = "0xab"
        with self.assertRaisesRegex(ValueError, "mixed capture"):
            audit.context(*data)

    def test_fit_excludes_early_frames_and_ambiguous_matches(self):
        clock = np.arange(200)*3000
        scores = np.eye(200, dtype="f")
        scores[:60] = 0
        pred, fit = audit.locate(clock, scores)
        self.assertEqual(fit["first_index"], 60)
        np.testing.assert_array_equal(pred, np.arange(200))
        scores[:, 0] = 1
        with self.assertRaisesRegex(ValueError, "weak late anchors"):
            audit.locate(clock, scores)

    def test_missing_or_reversed_controls_are_not_support(self):
        pred = np.arange(56)
        good = np.ones((56, 60), "f")
        bad = np.zeros_like(good)
        trials = [good, bad, bad]
        fit = dict(first_index=60)
        self.assertEqual([x["points"] for x in audit.discriminate(trials, pred, fit, "mock")], [12, 40])
        with self.assertRaisesRegex(ValueError, "held-out"):
            audit.discriminate(trials, pred, dict(first_index=55), "mock")
        for scores in ([bad, good, bad], [good, good, bad], [good, bad, good]):
            with self.assertRaisesRegex(ValueError, "do not distinguish"):
                audit.discriminate(scores, pred, fit, "mock")
