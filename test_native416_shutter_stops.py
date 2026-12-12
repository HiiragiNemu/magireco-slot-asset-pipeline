import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_shutter_stops as stops


def command(channel, op, delay, req, target=0xffffffff):
    words = [0]*22
    words[0], words[2], words[3], words[20], words[21] = channel, op, delay, req, target
    return words


def schedule():
    slots = {1035: (0, 0, 3), 1036: (0, 0, 3)}
    requests = {}
    for seq, (leaf, sid) in stops.SE.items():
        slots[sid] = (0, 0, 4)
        requests[seq] = [command(2, 1, 0, 438), command(2, 1, 719, 439),
                         command(3, 1, 710, leaf), command(0xe00380, 0x40000002, 700, seq)]
    requests[464].append(command(0x39c, 0x40000002, 700, 464))
    return requests, slots


class ShutterStops(unittest.TestCase):
    def test_only_one_parent_masks_channel_two(self):
        controls = stops.schedule(*schedule())
        self.assertEqual([k for k in controls if controls[k]], ["464"])
        for seq in stops.SE:
            t = stops.timing(seq, 100, 100+719*48)
            self.assertEqual(t["nominal_reopen_sample"]-t["nominal_boundary_sample"],
                             912 if seq == 464 else 0)

    def test_changed_stop_not_accepted(self):
        for index, value in ((0, 0x398), (3, 710), (20, 465), (21, 438)):
            requests, slots = schedule()
            requests[464][-1][index] = value
            with self.assertRaises(ValueError):
                stops.schedule(requests, slots)
        requests, slots = schedule()
        requests[466].append(command(2, 2, 700, 466))
        with self.assertRaises(ValueError):
            stops.schedule(requests, slots)
        with self.assertRaises(ValueError):
            stops.timing(464, 0, 718*48)

    def test_separation_and_negative_controls(self):
        rng = np.random.default_rng(42)
        refs = {sid: rng.normal(size=(70236, 2)) for sid in (1035, 1036, 1005, 3125)}
        other = refs[3125].copy()
        for ms, sid in ((710, 1005), (719, 1036)):
            i = ms*48
            other[i:] += refs[sid][:-i]
        for end, supported in ((700*48, False), (719*48, False), (70236, True)):
            mix = other.copy()
            mix[:end] += .6*refs[1035][:end]
            result = stops.measure(refs, mix, 464, True)
            self.assertEqual(result["post_open_tail_supported"], supported)
            self.assertAlmostEqual(result["620_700"]["gain"], .6)
            self.assertAlmostEqual(result["700_710"]["gain"], .6 if end > 700*48 else 0)

    def test_fail_closed_on_bad_sources(self):
        s = np.ones((100, 2))
        with self.assertRaises(ValueError):
            stops.isolate([s, s, s])
        with self.assertRaises(ValueError):
            stops.isolate([s, s*np.nan, s])
