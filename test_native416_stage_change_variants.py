import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_stage_change_variants as stage


class StageAuditTests(unittest.TestCase):
    def test_layout_bytes_are_not_start_frames(self):
        body = dict(host="body", frames="240", loop="120", layers="5", flags="[0, 3, 1]",
                    start="0", calls="0", non_movie="", layout_delta="20")
        effect = dict(body, host="effect", frames="30", loop="0", layers="2", flags="[0, 2, 0]",
                      layout_delta="0")
        layers = [dict(identity=name, host="effect" if name == "extra" else "body",
                       first=start, end=end, blend=blend, opacity=alpha)
                  for name, start, end, blend, alpha in [
                      ("flash", 0, 15, 2, 1.), ("base", 0, 120, 2, 0.30000001192092896),
                      ("base", 0, 120, 0, 1.), ("lp", 120, 240, 2, 0.30000001192092896),
                      ("lp", 120, 240, 0, 1.), ("extra", 0, 30, 2, 1.), ("extra", 0, 30, 0, 0.)]]
        self.assertEqual(stage.layout([body, effect], layers), ("flash", "base", "lp", "extra"))
        with self.assertRaises(ValueError):
            stage.layout([dict(body, start="20"), effect], layers)
        with self.assertRaises(ValueError):
            stage.layout([body, effect], layers[:-1])

    def test_exact_bounds_vs_full_search(self):
        rng = np.random.default_rng(591)
        for n in (1, 7, 15):
            a = rng.integers(0, 256, (n, 64), dtype=np.uint8)
            for b in (np.roll(a, 2, axis=0), 255-a, a[:, ::-1]):
                errors = [int(np.abs(a.astype(np.int16)-np.roll(b, -i, axis=0)).sum()) for i in range(n)]
                result = stage.phase(a, b)
                self.assertEqual(result["l1_min"], min(errors))
                self.assertEqual(result["offsets"], "|".join(str(i) for i in range(n) if errors[i] == min(errors)))
                self.assertEqual(result["full_comparisons"]+result["bounded"], n)

    def test_equal_block_sums_do_not_mean_equal_pixels(self):
        a = np.zeros((3, 32), np.uint8)
        a[:, 0] = 255
        result = stage.phase(a, a[:, ::-1])
        self.assertEqual((result["l1_min"], result["offsets"]), (1530, "0|1|2"))
        with self.assertRaises(ValueError):
            stage.phase(a, a[1:])

    def test_success_requires_both_commands(self):
        stop = dict(operation="STOP_CHANNEL", nominal_slots_1="3", bus="", delay_ms="0",
                    command_index="0", request="2010")
        play = dict(stop, operation="PLAY", nominal_slots_1="32", bus="SE", command_index="1",
                    ref20="2009", sound_id="8806", ogg="snd_08806_bank32_ogg_09726.ogg")
        self.assertEqual(stage.commands([stop, play], True), play)
        for seq in ([play], [play, stop], [stop, dict(play, ogg="snd_08830_bank15_ogg_09750.ogg")],
                    [dict(stop, nominal_slots_1="32"), play]):
            with self.assertRaises(ValueError):
                stage.commands(seq, True)

    def test_absent_selector_not_a_new_predecessor(self):
        events = [dict(event="a", selector_visits="131:0:2"), dict(event="b", selector_visits="131:0:4")]
        routes = [dict(row="0", selectors="2|4", native="a|b")]
        self.assertEqual(stage.slot.validate_visits(events, routes, 131), 2)
        with self.assertRaises(ValueError):
            stage.slot.validate_visits(events, [dict(routes[0], selectors="3|4")], 131)
