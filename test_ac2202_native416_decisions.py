import unittest

from tools.frida_runtime_probe import audit_ac2202_native416_decisions as audit


class DecisionsTest(unittest.TestCase):
    def test_exact_and_partial_end(self):
        for samples, end, extra in [(9000, 6, []), (9600, 6, []), (9601, 7, [(2, 3)]),
                                    (16000, 10, [(2, 6)]), (16001, 11, [(2, 6), (2, 3)])]:
            n, spans = audit.plan(2, 6, samples, 2)
            self.assertEqual((end, [(0, 2), (2, 6)]+extra), (n, spans))
            self.assertGreaterEqual(n*1600, samples)

    def test_no_invented_loop(self):
        for args in [(0, 6, 48000, 0), (1, 6, 45000, 2), (6, 6, 400, 6), (2, 6, 0, 2)]:
            with self.assertRaises(ValueError):
                audit.plan(*args)

    def test_reject_gap_and_wrong_blend(self):
        host = dict(frames="6", loop="2", status="STRUCTURAL_KEY", start="0", layout_delta="0",
                    flags="[0, 3, 1]", calls="0", fields="[0,5,0,5,0,5,-1]", event="e", host="h")
        a = dict(event="e", host="h", role="primary", status=host["status"], source="a", authored="a",
                 identity="k", first="0", end="2", width="416", height="232", source_frames="2",
                 layout_frames="2", cut_frames="6", cut_offset="0", blend="0", opacity="1.0", xy="[512,288]")
        b = dict(a, identity="j", source="a_LP", authored="a_LP", first="2", end="6",
                 source_frames="4", layout_frames="4")
        self.assertEqual(audit.source_spans([b, a], host, 10000)[0], 7)
        for override in [dict(first="3"), dict(blend="1"), dict(width="512"), dict(source="other")]:
            with self.assertRaises(ValueError):
                audit.source_spans([a, b | override], host, 10000)
