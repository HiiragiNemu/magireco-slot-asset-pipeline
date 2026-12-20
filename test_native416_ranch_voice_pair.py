import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_ranch_voice_pair as audit


class RanchWaveforms(unittest.TestCase):
    def test_endpoints_and_polarity(self):
        target = np.array([[1., -1.], [2., -2.], [4., -4.]])
        for pos in (0, 5, 6):
            samples = np.zeros((9, 2))
            samples[pos:pos+3] = -.35*target
            result = audit.scan(samples, target)
            self.assertEqual(result, {"valid_offsets": 7, "gain": -.35, "peak_offset": pos})

    def test_complete_wave_only(self):
        voice = np.array([[1., -1.], [-1., 1.]])
        self.assertEqual(audit.scan(voice, voice), {"valid_offsets": 1, "gain": 1., "peak_offset": 0})
        for signal, ref in [(voice[:1], voice), (voice, voice*0), (voice, voice[:, :1]), (voice*np.nan, voice)]:
            with self.assertRaises(ValueError):
                audit.scan(signal, ref)

    def test_no_automatic_borrowing(self):
        wave = np.zeros((12, 2))
        stems = {k: (0, wave) for k in ("1065", "4031", "4034", "4035")}
        with self.assertRaises(ValueError):
            audit.chapter(wave, audit.B, stems, wave, .35)
