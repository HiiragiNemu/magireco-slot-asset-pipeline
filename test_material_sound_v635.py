import unittest

import numpy as np

from tools.frida_runtime_probe import material_sound_v635 as sound


class AudioReview(unittest.TestCase):
    def test_silence_is_not_zero_correlation(self):
        x = sound.comparison_cells(dict(best_score=None, nominal_score=0, screen_hit=False))
        self.assertEqual(x, dict(best_score="", nominal_score=0, screen_hit=False))

    def test_dual_channel_detection_first_end_exclusive_and_overflow(self):
        samples = np.zeros((1600, 2), dtype="<i4")
        quiet = sound.signal(samples.tobytes(), 1)
        self.assertEqual((quiet["nonzero"],quiet["first"],quiet["end"]), (0,"",""))
        samples[0,1] = -2**31
        samples[1599,0] = 45
        actual = sound.signal(samples.tobytes(), 1)
        self.assertEqual((actual["nonzero"],actual["first"],actual["end"]), (2,0,1600))
        self.assertEqual(actual["peak"], 2**31)
        self.assertFalse(actual["mono"])
        self.assertNotEqual(actual["pcm_sha256"], quiet["pcm_sha256"])
        with self.assertRaises(ValueError):
            sound.signal(samples.tobytes()[:-8], 1)

    def test_layer_bounds_clock_and_explicit_host(self):
        x = dict(identity="main:2830", name="layer2", frames="55", hosts="c22_23_24", owner="ac1204")
        layer = dict(identity=x["identity"], source=x["name"], family=x["owner"], host=x["hosts"],
                     status="STRUCTURAL_KEY", cut_offset="0", source_frames="55", cut_frames="402",
                     first="47", end="102")
        sound.bind(layer, x)
        for kw in [dict(first="0"), dict(cut_offset="1"), dict(cut_frames="100"),dict(host="wrong"),
                   dict(status="LOCAL_FRAME"), dict(identity="other")]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                sound.bind(dict(layer, **kw), x)

    def test_music_is_recorded_but_not_tested_as_voice(self):
        def row(bus):
            return dict(event="ac1204_018", origin="event", request="1192",bus=bus,
                        sound_id="4817",host="",sha256="X",start_sample="672",samples="36280",
                        source_sha256="X",nominal="672",projected="800",length="36280",blocked=str(bus=="BGM"))
        cue = row("SE")
        items = [cue, row("BGM")]
        self.assertEqual(sound.context(items, items), [cue])
        for kw in [dict(source_sha256="other"),dict(nominal="800"),dict(blocked="True")]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                sound.context([cue], [dict(cue, **kw)])
        with self.assertRaises(ValueError):
            sound.context([cue, cue], [cue])
        with self.assertRaises(ValueError):
            sound.context([row("unknown")], [row("unknown")])
