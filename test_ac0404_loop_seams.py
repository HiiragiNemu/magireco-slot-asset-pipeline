import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac0404_loop_seams as audit


class LoopSeams(unittest.TestCase):
    def test_partial_last_pass_and_non_loop_host(self):
        host = dict(fields="[0, 4, 0, 4, 0, 4, -1]", flags="[0, 3, 1]")
        layer = dict(loop="2", first="2", end="5", child_frames="5")
        self.assertEqual(audit.local_clock(host, layer, 9), ([0, 1, 2, 3, 4, 2, 3, 4, 2], [5, 8]))
        with self.assertRaises(ValueError):
            audit.local_clock(dict(host, flags="[0, 1, 1]"), layer, 9)

    def test_luma_is_signed_and_does_not_include_chroma(self):
        color = np.array([[0, 255, 0], [255, 0, 255], [128, 0, 64]], dtype=np.uint8)
        self.assertEqual(audit.distances(color, 2), [383, 510, 127])

    def test_repeated_plate_not_repeated_composite(self):
        clock = [0, 1, 2, 3, 1]
        effect = [dict(frame=i, body="k", body_frame=t-1, rgb_sha256=str(i))
                  for i, t in enumerate(clock)]
        frames = [dict(source_frame=i, picture="rgb:"+str(i)) for i in range(len(clock))]
        args = frames, clock, 1, "k", ["A", "A", "B"], effect
        self.assertEqual(audit.check_plate(*args), [(2, False)])
        frames[-1]["source_frame"] = 1
        with self.assertRaisesRegex(ValueError, "editorial"):
            audit.check_plate(*args)
        frames[-1]["source_frame"] = 4
        effect[-1]["body_frame"] = 1
        with self.assertRaisesRegex(ValueError, "effect reset"):
            audit.check_plate(*args)

    def test_audio_restarts_and_extra_calls_rejected_before_decode(self):
        src = [dict(request=str(i), path="unused", samples=2, pcm_sha256="hash", sha256="file",
                    bus=bus, start=0, end=2, parent="p", slot="s")
               for i, bus in enumerate(("VOICE", "SE"))]
        moved = [dict(z, start=0, end=2, file_sha256="file") for z in src]
        with self.assertRaisesRegex(ValueError, "retimed"):
            audit.verify_sound(1, [{}], src, moved, {})
        with self.assertRaisesRegex(ValueError, "count"):
            audit.verify_sound(0, [{}], src, moved+moved, {})
