import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_native416_paint_rocket_tails as t


class TailAudit(unittest.TestCase):
    def setUp(self):
        self.tick = dict(event="a", held="True", silent="True", text=t.EMPTY,
                         stereo=t.SILENCE, picture_pair="p")

    def test_leaves_the_first_identical_silent_hold(self):
        self.assertEqual(t.trim([self.tick] * 17), 1)
        self.assertEqual(t.trim([self.tick]), 1)
        with self.assertRaisesRegex(ValueError, "mixed event"):
            t.trim([self.tick, dict(self.tick, event="b")])

    def test_no_trim_across_authored_frames_text_audio_or_a_picture_change(self):
        for change in (dict(held="False"), dict(text="caption"), dict(silent="False"),
                       dict(stereo="signal"), dict(picture_pair="q")):
            with self.subTest(change=change):
                stop = dict(self.tick, **change)
                self.assertEqual(t.trim([self.tick, stop, self.tick, self.tick]), 3)
                self.assertEqual(t.trim([self.tick, self.tick, stop]), 3)

    def test_rejects_reordered_chapters(self):
        with self.assertRaisesRegex(ValueError, "order changed"):
            t.bind_routes([dict(path="a>b", first="0|55", deferred="")],
                          dict(a=dict(first=0, out=50), b=dict(first=55, out=10)))

    def test_stem_may_not_hide_behind_a_silent_mix(self):
        wave = np.zeros((t.SPF + 1, 2), "<f4")
        wave[-1] = (0.25, -0.25)
        cue = dict(source="effect.ogg", sha256="test", granule=len(wave), start_sample=0,
                   samples=len(wave), unit="a", request="1", bus="SE")
        row = dict(group=7, event="a", pcm_sha256=t.sha(wave))
        with patch.object(t.prev.ogg, "exact", return_value=wave):
            with self.assertRaisesRegex(ValueError, "nonzero discarded signal"):
                t.audio_row(cue, row, 1, {})
            wave[-1] = 0
            row["pcm_sha256"] = t.sha(wave)
            self.assertEqual(t.audio_row(cue, row, 1, {})["trimmed"], 1)
