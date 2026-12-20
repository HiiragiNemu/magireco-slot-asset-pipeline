import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac0404_edit_contract as a


class FamilyEditContract(unittest.TestCase):
    def test_caps_end_exclusive_and_eos(self):
        self.assertEqual([a.ceil_frame(z) for z in [0, 1599, 1600, 1601, 144001, 207029]],
                         [0, 1, 1, 2, 91, 130])

    def test_alias_chain_flattens_but_saves_last_four(self):
        source = list(range(107))+list(range(107, 120))*3+list(range(146, 150))
        pair = {a.A: source, a.B: source}
        sound = {a.A: 130001, a.B: 155147}
        text = {a.A: 76, a.B: 97}
        keep, aliases = a.audit_aliases(pair, sound, text)
        self.assertEqual(len(aliases), 79)
        self.assertEqual(keep[a.A], list(range(97)))
        self.assertEqual(keep[a.B], list(range(120))+list(range(146, 150)))
        self.assertEqual(a.destination(a.A, 145), (a.B, 119))
        self.assertEqual(a.destination(a.A, 146), (a.B, 146))
        for event in pair:
            with self.assertRaisesRegex(ValueError, "live media"):
                a.audit_aliases(pair, sound | {event: 97*a.S+1}, text)
            with self.assertRaisesRegex(ValueError, "live media"):
                a.audit_aliases(pair, sound, text | {event: 98})
        with self.assertRaisesRegex(ValueError, "different picture"):
            a.audit_aliases(pair | {a.B: source[:-1]+["changed"]}, sound, text)

    def test_only_declared_suffix_and_just_enough(self):
        def row(n, start):
            return dict(role="BODY", child_frames=n, first=start, end=n, loop=start)
        self.assertEqual(a.extension(a.ENTRY, 99, 31, [row(99, 79)]), list(range(79, 99))+list(range(79, 90)))
        self.assertEqual(a.extension(a.BRIDGE, 70, 21, [row(70, 40)]), list(range(40, 61)))
        for event, start in ((a.BRIDGE, 39), (a.A, 40)):
            with self.assertRaisesRegex(ValueError, "unverified"):
                a.extension(event, 70, 21, [row(70, start)])
        with self.assertRaisesRegex(ValueError, "missing loop plate"):
            a.extension(a.BRIDGE, 70, 21, [row(70, 40) | dict(end=69)])

    def test_silence_is_zero_but_two_opposing_voices_do_not_cancel(self):
        x = dict(start=10, end=12, request="x", slot="9", bus="VOICE")
        y = x | dict(request="y", slot="10")
        z = np.zeros((2, 2), dtype="<f4")
        self.assertEqual(a.audio_key([], {}, 0), a.audio_key([x], {"x": -z}, 0))
        v = z.copy()
        v[0, 0] = 0.000001
        waves = {"x": v, "y": -v}
        self.assertNotEqual(a.audio_key([x, y], waves, 0), a.audio_key([], {}, 0))
        self.assertEqual(a.audio_key([x, y], waves, 0), a.audio_key([y, x], waves, 0))
        self.assertNotEqual(a.audio_key([x], waves, 0), a.audio_key([x | dict(start=11, end=13)], waves, 0))
        self.assertEqual(a.overlaps(a.A, [x, y], waves)[0]["samples"], 2)
        with self.assertRaisesRegex(ValueError, "same-slot"):
            a.overlaps(a.A, [x, y | dict(slot="9")], waves)

    def test_no_unknown_bus_and_no_bgm_sibling_rewrite(self):
        with self.assertRaisesRegex(ValueError, "retained route"):
            a.partition([dict(bus="UNKNOWN", slot="8", policy="CHECK_VOICE_OR_SE")])
        with self.assertRaisesRegex(ValueError, "BGM route"):
            a.partition([dict(bus="BGM", slot="4", policy="EXCLUDE_BGM")])
        with self.assertRaisesRegex(ValueError, "sibling"):
            a.partition([dict(request="226", bus="BGM", slot="50", policy="EXCLUDE_BGM")])

    def test_one_chapter_per_result_not_one_per_row(self):
        ids = [f"case-{i}" for i in range(14)]
        chapters = [dict(event=z, first=i*100) for i, z in enumerate([a.ENTRY, a.BRIDGE]+ids)]
        table = [dict(entry=a.ENTRY, optional=a.BRIDGE, result=name, direct_row=i, optional_row=i+14)
                 for i, name in enumerate(ids)]
        rows = a.coverage(table, chapters)
        self.assertEqual(rows[1]["chapter_starts"], "0|300")
        self.assertEqual(rows[15]["chapter_starts"], "0|100|300")
        table[2]["optional_row"] = 1
        with self.assertRaisesRegex(ValueError, "incomplete selector"):
            a.coverage(table, chapters)
