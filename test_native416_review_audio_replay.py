import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import audit_native416_review_audio_replay as ar


class ReplayTest(unittest.TestCase):
    def test_overlap_before_gain_and_silent_end(self):
        x = np.arange(6, dtype="<f4").reshape(3, 2)
        buf = ar.compose(5, 4, .25, [(0, x), (1, x)])
        np.testing.assert_array_equal(buf, np.array([[0, 1], [2, 4], [6, 8], [4, 5], [0, 0]])/4)

    def test_stem_cannot_spill(self):
        x = np.ones((3, 2), "<f4")
        for p in (-1, 2):
            with self.assertRaises(ValueError):
                ar.compose(5, 4, .5, [(p, x)])

    def test_reject_wrong_input_before_spawning(self):
        with patch.object(ar.subprocess, "check_output") as run:
            for x in (np.ones((8, 2)), np.ones((10, 1), "<f4"), np.full((2, 2), np.nan, "<f4")):
                with self.assertRaises(ValueError):
                    ar.payload(x, 192)
            run.assert_not_called()

    def test_payload_is_not_pcm_digest(self):
        with patch.object(ar.subprocess, "check_output", return_value=b"SHA256="+b"a"*64) as runner:
            data = np.zeros((4800, 2), "<f4")
            self.assertEqual(ar.payload(data, 256), "A"*64)
            self.assertIn("256k", runner.call_args.args[0])
            self.assertEqual(runner.call_args.args[0][-1], "pipe:1")
            runner.return_value = b"SHA256=aa"
            with self.assertRaises(ValueError):
                ar.payload(data, 192)

    def test_do_not_collapse_edition_identities(self):
        for rows in ([dict(edition=x, aac="A") for x in ("ja", "ja", "none")],
                     [dict(edition=x, aac=x) for x in ("ja", "zh", "none")]):
            with self.assertRaises(ValueError):
                ar.deliver({}, rows)


if __name__ == "__main__":
    unittest.main()
