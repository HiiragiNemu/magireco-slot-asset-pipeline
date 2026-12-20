import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_held_aac_replay as ar


class HeldReplay(unittest.TestCase):
    def test_packets_parse_only_bound_adts(self):
        frame = bytes.fromhex("fff14c80013ffc") + b"ab"
        self.assertEqual(list(ar.packets(frame*2)), [b"ab", b"ab"])
        for bad in (frame[:6], frame[:-1], frame+b"?", frame.replace(b"L", b"P"),
                    frame.replace(bytes([252]), bytes([253]))):
            with self.assertRaises(ValueError):
                list(ar.packets(bad))

    def test_transport_priming(self):
        y = np.zeros((4800, 2), "<f4")
        y[1100:1380] = .25
        out, digest, packets = ar.transcode(y)
        back = ar.decode(out, len(y))
        self.assertEqual(len(packets), 6)
        self.assertEqual(len(digest), 64)
        self.assertGreater(float(back[1100:1380].mean()), .20)
        self.assertLess(float(np.max(np.abs(back[2100:2300]))), .02)

    def test_no_unbound_or_invalid_edit(self):
        row = dict(frames=1)
        z = dict(action="ALIAS_NO_REPLAY", group="26", request="946")
        with self.assertRaises(ValueError):
            ar.restore(row, [z], [], None)
        with self.assertRaises(ValueError):
            ar.restore(row, [dict(action="FULL", sha256="x", start=0, old_end=1, end=1)],
                       [], lambda h: np.ones((2, 2), "<f4"))

    def test_separate_old_and_new_prefixes(self):
        x = np.ones((140, 2), "<f4")*.1
        new = np.zeros((1600, 2), "<f4")
        new[:140] = x
        old = new.copy()
        old[12:] = 0
        row = dict(frames=1, gain=1., legacy_pcm=ar.sha(old), corrected_pcm=ar.sha(new),
                   modified_positions=128)
        cue = dict(event="e", request="q", sha256="x", start=0, old_end=12, end=140,
                   action="RESTORE_SIGNAL", bus="VOICE", chapter_slack=0, page_slack=0,
                   tail_pcm_sha256=ar.sha(x[12:]))
        a, b, edits, _ = ar.restore(row, [cue], [cue], lambda _: x)
        self.assertEqual(len(edits), 1)
        np.testing.assert_array_equal(a, old)
        np.testing.assert_array_equal(b, new)
        with self.assertRaises(ValueError):
            ar.restore(row, [cue], [dict(cue, page_slack=-1)], lambda _: x)


if __name__ == "__main__":
    unittest.main()
