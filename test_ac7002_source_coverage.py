import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac7002_source_coverage as film


class SourceTraceTests(unittest.TestCase):
    @staticmethod
    def sequence(n, mode, loop=0):
        return dict(frames=str(n), loop=str(loop), cut_frames=str(n+3), event="e", host="h",
                    role="primary", status="STRUCTURAL_KEY", calls="0", start="0", cut_offset="0",
                    layers="1", fields=str([0, n-1]*3+[-1]), flags=str([0, mode, 1]), sha256="digest")

    @staticmethod
    def layer(a, b, name="a"):
        return dict(first=str(a), end=str(b), identity=name, host="h", event="e", source_frames=str(b-a),
                    layout_frames=str(b-a), width="416", height="232", opacity="1.0", blend="0")

    def test_holds_not_loops(self):
        for mode, expected, label in ((1, [4, 4, 4], "HOLD"), (2, [0, 1, 2], "REPLAY")):
            seq, kind = film.expand(self.sequence(5, mode), [self.layer(0, 5)], {})
            self.assertEqual(([i for _, i in seq[5:]], kind), (expected, label))

    def test_jump_past_intro(self):
        host = dict(self.sequence(6, 3, 2), layers="2")
        seq, kind = film.expand(host, [self.layer(0, 2), self.layer(2, 6, "b")], {})
        self.assertEqual((seq[6:], kind), ([("b", 0), ("b", 1), ("b", 2)], "REPLAY"))

    def test_zero_requires_upstream_clock(self):
        proof = dict(host_sha256="digest", event="e", clock=film.cz.inv.bc.fingerprint([0, 1, 2, 0, 1, 2]))
        seq, _ = film.expand(self.sequence(3, 3), [self.layer(0, 3)], proof)
        self.assertEqual(seq[:3], seq[3:])
        with self.assertRaises(ValueError):
            film.expand(self.sequence(3, 3), [self.layer(0, 3)], dict(proof, clock="wrong"))

    def test_gap_overlap_alias_and_opacity_rejected(self):
        host = dict(self.sequence(6, 3, 2), layers="2")
        for bad in (self.layer(1, 6, "b"), self.layer(3, 6, "b"), self.layer(2, 6),
                    dict(self.layer(2, 6, "b"), opacity="0.5")):
            with self.assertRaises(ValueError):
                film.expand(host, [self.layer(0, 2), bad], {})

    def test_planes_are_flipped_separately(self):
        x = np.arange(24, dtype=np.uint8)[None]
        y = film.flip(x, 4, 4)
        self.assertEqual(y[0, [0, 12, 16, 18, 20, 22]].tolist(), [12, 0, 18, 16, 22, 20])
        np.testing.assert_array_equal(film.flip(y, 4, 4), x)

    def test_neighbor_margins_do_not_wrap_or_drop_ties(self):
        x = np.repeat(np.array([[0], [200], [200]], dtype="u1"), film.Y*3//2, axis=1)
        for ref, count in ((x, 0), (x[::-1], 1), (np.full_like(x, 100), 2)):
            deltas = film.compare(x, ref)
            self.assertEqual(list(deltas), [1, 2])
            for name in ("yuv", "luma4"):
                self.assertEqual(film.summarize(list(deltas.values()), name), (1, count))
        with self.assertRaises(ValueError):
            film.compare(x, x[:-1])


if __name__ == "__main__":
    unittest.main()
