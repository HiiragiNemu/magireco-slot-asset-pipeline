import unittest

from tools.frida_runtime_probe import audit_native416_contiguous_plans as audit


class ContiguousPlanTests(unittest.TestCase):
    def test_same_slot_half_open(self):
        a = dict(start=10, end=20, slot="8")
        self.assertEqual(audit.overlap(a, dict(a)), 10)
        self.assertEqual(audit.overlap(a, dict(a, start=20, end=23)), 0)
        self.assertEqual(audit.overlap(a, dict(a, slot="7")), 0)
        self.assertEqual(audit.overlap(a, dict(a, start=6, end=11)), 1)

    def test_primary_grid(self):
        z = dict(issues="TAIL_POLICY", other_size=0, primary_frames="8", outside=1)
        h = dict(start="0", frames="8", layers="2", status="STRUCTURAL_KEY", non_movie="", loop="4")
        a = dict(blend="0", opacity="1.0", source_frames="4", layout_frames="4", xy="[512,288]",
                 width="416", height="232", first="0", end="4", source="A")
        lp = dict(a, source="A_LP", first="4", end="8")
        b = dict(blocked="False", nominal="0", projected="0", bus="SE")

        def gate(first=a, last=lp, control=h, binding=b):
            return audit.screen(z, [first, last], [control], [binding], [{}])

        self.assertEqual(gate(), "PLANNED")
        self.assertEqual(gate(control=dict(h, loop="0")), "NO_BOUND_REPEAT")
        self.assertEqual(gate(last=dict(lp, first="3")), "GAP_OR_OVERLAP")
        self.assertEqual(gate(first=dict(a, width="512")), "MIXED_SIZE")
        self.assertEqual(gate(last=dict(lp, blend="1")), "GEOMETRY")
        self.assertEqual(gate(binding=dict(b, bus="BGM")), "SOUND")
        self.assertEqual(gate(binding=dict(b, blocked="True")), "SOUND")

    def test_repeat_only_bound_tail(self):
        host = dict(frames="6", loop="2", host="A", flags="[0, 3, 1]")
        a = dict(host="A", role="primary", cut_offset="0", cut_frames="6", identity="x", source="A",
                 authored="A", status="STRUCTURAL_KEY", width="416", height="232",
                 source_frames="2", first="0", end="2")
        b = dict(a, identity="y", source="A_LP", authored="A_LP", source_frames="4", first="2", end="6")
        bank = {q["identity"]: dict(name=q["source"], frames=q["source_frames"], raw_sha256="hash")
                for q in [a, b]}
        stop = audit.SPF*10+1
        parts = audit.sequence("e", [a, b], host, bank, stop)
        self.assertEqual([(i["identity"], i["local_end"]) for i in parts],
                         [("x", 2), ("y", 4), ("y", 4), ("y", 1)])
        self.assertFalse(any(i["retrigger_audio"] for i in parts))
        with self.assertRaisesRegex(ValueError, "no loop flags"):
            audit.sequence("e", [a, b], dict(host, flags="[0, 2, 1]"), bank, stop)
