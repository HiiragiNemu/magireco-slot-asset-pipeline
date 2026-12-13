import unittest

import numpy as np

from tools.frida_runtime_probe import repair_ac6007_editorial_control as bear


class BearEditorialChecks(unittest.TestCase):
    def test_never_round_down_a_single_live_sample(self):
        wave = np.zeros((480001, 2), dtype="<f4")
        wave[479999, 0] = 1
        self.assertEqual(bear.ceil_frame(bear.audible(wave)), 300)
        wave[-1, 1] = 1e-12
        self.assertEqual(bear.ceil_frame(bear.audible(wave)), 301)
        self.assertEqual(301*bear.SPF-bear.audible(wave), 1599)
        wave[-1, 1] = np.nan
        for bad in (wave, wave[:, :1], np.zeros((2, 2)), np.ones(5)):
            with self.assertRaises(ValueError):
                bear.audible(bad)

    def test_946_needs_identical_picture_and_sample_phase(self):
        common = [(("WIN", i),) for i in range(260)]
        schedule = {e: ([((e, k),) for k in range(shift+solo)] + common[solo:], [])
                    for e, shift, solo in zip(bear.WINS, (155, 180, 190), (105, 80, 145))}
        waves = {"x": np.zeros((423973, 2), "f")}
        waves["x"][:404544] = .1
        cues = [dict(unit=e, request=946, sha256="x", samples=423973, start_sample=shift*bear.SPF,
                     bus="SE", sound_id=3450) for e, shift in zip(bear.WINS, (155, 180, 190))]
        table = bear.tail_map(schedule, cues, waves)
        self.assertEqual([x["frames"] for x in table.values()], [155, 115])
        self.assertEqual([x["canonical_first"] for x in table.values()], [285, 325])
        for bad in (dict(sha256="y"), dict(request=999), dict(start_sample=155*bear.SPF+1),
                    dict(bus="VOICE"), dict(samples=423974)):
            with self.assertRaises(ValueError):
                bear.tail_map(schedule, [dict(cues[0], **bad)]+cues[1:], waves)
        schedule[bear.SOLO][0][260] = (("OTHER", 105),)
        with self.assertRaises(ValueError):
            bear.tail_map(schedule, cues, waves)

    def test_dialogue_and_branch_se_cannot_be_cut_by_shared_effect(self):
        w = np.zeros((4*bear.SPF, 2), dtype="<f4")
        w[2*bear.SPF-1, 0] = .5
        event = bear.SOLO
        args = (event, {event: ([0]*4, [0]*4)}, {event: {"source_first": 2}})
        cue = dict(unit=event, request=2200, start_sample=0, bus="SE", sha256="a")
        self.assertEqual(bear.limits(*args, [cue], {"a": w}, []), 2)
        for q in (dict(cue, start_sample=1), dict(cue, bus="VOICE")):
            with self.assertRaises(ValueError):
                bear.limits(*args, [q], {"a": w}, [])
        with self.assertRaises(ValueError):
            bear.limits(*args, [cue], {"a": w}, [dict(event=event, base=6, new_end=9)])

    def test_tail_extension_uses_both_independent_intro_loops(self):
        e = bear.INTRO
        layers = [dict(host="A", start=0, end=4, event=e, sha256="x"),
                  dict(host="B", start=1, end=4, event=e, sha256="y")]
        hosts = [dict(host=h, event=e, flags=[0, 3, 1], offset=0, end_exclusive=4,
                      first_pass_end=4, scene_loop=1) for h in ("A", "B")]
        native = [(("x", 0),)]+[(("x", i), ("y", i-1)) for i in range(1, 4)]
        seq = bear.picture_schedule(e, {e: (native, native)}, hosts, layers, 7, {})
        self.assertEqual(seq[:4], native)
        self.assertEqual(seq[4:], [(("x", 1), ("y", 1)), (("x", 2), ("y", 2)), (("x", 3), ("y", 1))])
        # A different valid loop cannot be distinguished from the first pass alone.
        hosts[1]["scene_loop"] = 2
        other = bear.picture_schedule(e, {e: (native, native)}, hosts, layers, 7, {})
        self.assertEqual(other[:4], native)
        self.assertNotEqual(other[4:], seq[4:])
        hosts[1]["scene_loop"] = 3
        with self.assertRaises(ValueError):
            bear.picture_schedule(e, {e: (native, native)}, hosts, layers, 7, {})

    def test_first_pass_outside_parent_still_covered(self):
        e = "ac6007_003"
        full = [(("x", j),) for j in range(173)]
        schedule = {e: (full[:120], full)}
        hosts = [dict(host="A", event=e, flags=[0, 3, 1], offset=0, end_exclusive=120,
                      first_pass_end=173, scene_loop=105)]
        layers = [dict(host="A", start=0, end=173, event=e, sha256="x")]
        self.assertEqual(bear.limits(e, schedule, {}, [], {}, []), 173)
        self.assertEqual(bear.picture_schedule(e, schedule, hosts, layers, 173, {}), full)
        with self.assertRaises(ValueError):
            bear.picture_schedule(e, schedule, hosts, layers, 120, {})

    def test_no_editorial_hold_behind_wins(self):
        for e in bear.WINS:
            with self.assertRaises(ValueError):
                bear.picture_schedule(e, {e: ([1], [1])}, [], [], 2, {})
        with self.assertRaises(ValueError):
            bear.picture_schedule(bear.LOSS, {bear.LOSS: ([(1,), (2,)], [])}, [], [], 3, {})
