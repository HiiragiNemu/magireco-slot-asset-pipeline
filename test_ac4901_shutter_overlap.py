import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac4901_shutter_overlap as audit


class ShutterOverlapTests(unittest.TestCase):
    def setUp(self):
        self.pcm = np.zeros((audit.END*audit.SPF, 2), dtype="<f4")
        self.pcm[153567, 1] = .5
        self.unit = dict(unit="ac4901_105", old_start=0, old_end=audit.END, start_frame=2,
                         end_frame_exclusive=2+audit.END, pcm_sha256=audit.sha(self.pcm))
        self.cues = [dict(unit=self.unit["unit"], request=q, sound=s, bus="SE",
                          start=3200+a, end=3200+b) for q, s, a, b in [
                              (438, 1035, 0, 70236), (419, 1005, 34080, 160082), (439, 1036, 34512, 141617)]]

    def hit(self):
        return audit.witness(self.unit, self.cues, [], self.pcm)

    def test_zero_padding_protected_until_whole_frame(self):
        q = self.hit()
        self.assertEqual((q["main_overrun_samples"], q["protected_until"]), (82, 101))
        self.cues.insert(1, dict(self.cues[0], request=893, sound=3125, end=3200+151013))
        self.assertTrue(self.hit()["extra_se"])
        self.cues[1]["bus"] = "BGM"
        with self.assertRaises(ValueError):
            self.hit()

    def test_protect_caption_and_duration_even_when_silent(self):
        with self.assertRaises(ValueError):
            audit.witness(self.unit, self.cues, [dict(unit=self.unit["unit"])], self.pcm)
        self.unit["end_frame_exclusive"] -= 1
        with self.assertRaises(ValueError):
            self.hit()

    def test_reject_sound_after_boundary_and_short_file(self):
        self.pcm[160000, 0] = .01
        self.unit.update(pcm_sha256=audit.sha(self.pcm))
        with self.assertRaises(ValueError):
            self.hit()
        self.pcm = self.pcm[:160000]
        self.unit.update(pcm_sha256=audit.sha(self.pcm))
        with self.assertRaises(ValueError):
            self.hit()

    def test_reference_survives_and_no_partial_cue(self):
        q = self.hit()
        peer = dict(q, unit=audit.WITNESS, start=600)
        frames = list(range(audit.END))
        row, = audit.propose([q, peer], frames)
        self.assertEqual((row["first"], row["end"], row["count"], row["peer_first"]), (103, 500, 397, 701))
        for k, v in (("start", 499), ("protected_until", 100), ("safe_suffix_sha", "x"),
                     ("last_sound_exclusive", 160000)):
            with self.assertRaises(ValueError):
                audit.propose([q, dict(peer, **{k: v})], frames)
        with self.assertRaises(ValueError):
            audit.propose([q, peer], frames[:-1]+[frames[-2]])

    def test_dont_treat_full_open_as_closed(self):
        alpha = np.full((30, 232, 416), 255, dtype=np.uint8)
        for a, n in zip(alpha, [55680, 51968, 41760, 28304, 13920]):
            a.flat[:n] = 0
        alpha[21:, 0, 0] = 1
        base = np.broadcast_to(alpha[7], (480, 232, 416))
        mask = audit.overlay_contract(alpha, base)
        self.assertTrue(mask[4]["prior_exposed"])
        self.assertFalse(mask[5]["prior_exposed"])
        self.assertTrue(mask[20]["base_hidden"])
        alpha[5, 2, 2] = 0
        with self.assertRaises(ValueError):
            audit.overlay_contract(alpha, base)


if __name__ == "__main__":
    unittest.main()
