"""Project gates for the 7-story suffix-only revision."""
from copy import deepcopy
import unittest

import numpy as np

from tools.frida_runtime_probe import build_native416_review_coverage as coverage
from tools.frida_runtime_probe import repair_native416_story_digest as fix


def window(i, length):
    base = 2550*i
    return dict(family="ac7101", event=f"ac7101_{i+1:03}", first=base+1500-length, first_end=base+1500,
                second=base+2550-length, second_end=base+2550, distinct=17, length=length,
                evidence="v76r3_parent_keys", start=1050-length, different=1050-length,
                se_end_ms=50080, voice_end_ms=14000, subtitle_end_ms=15000)


class DigestEdits(unittest.TestCase):
    def test_preserves_nonmatching_entry_and_result(self):
        cuts = fix.edit("ac7101", [window(0, 690), window(1, 606)])
        self.assertEqual([x["start_frame"] for x in cuts], [0, 1860, 3804])
        self.assertEqual([x["end_frame_exclusive"] for x in cuts], [1860, 3804, 3834])
        self.assertEqual(sum(x["removed_frames"] for x in cuts), 1296)
        self.assertEqual(fix.filter_expr(cuts),
                         "select='between(n,0,1859)+between(n,2550,4493)+between(n,5100,5129)',settb=1/30,setpts=N")

    def test_refuse_unproven_or_late_cues(self):
        first, other = window(0, 690), window(1, 606)
        for field, value in (("evidence", "child_local"), ("first", 0), ("second", 1800),
                             ("se_end_ms", 63000), ("voice_end_ms", 62000), ("subtitle_end_ms", 62001),
                             ("event", "ac7102_001"), ("distinct", 1), ("different", 0)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                fix.edit("ac7101", [dict(first, **{field: value}), other])
        with self.assertRaises(ValueError):
            fix.edit("ac7108", [first, other])

    def test_nonzero_sample_blocks_trim(self):
        wave = np.zeros((3264, 2), "f4")
        cut = dict(source_first=0, source_end=1, removed_end=2)
        wave[1599] = [.4, -.1]
        wave[3200:] = .01
        result = fix.select_pcm(wave, cut)
        self.assertTrue(np.array_equal(result, wave[:1600]))
        for sample in [1600, 3199]:
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                test = wave.copy()
                test[sample, 0] = 1e-20
                fix.select_pcm(test, cut)
        with self.assertRaises(ValueError):
            fix.select_pcm(wave[:3199], cut)

    def test_binding_and_replacement_set(self):
        previous = dict(release_id=fix.grid.RELEASE)
        plan = fix.read(fix.PLAN)
        fix.guard(plan, previous)
        self.assertEqual(7*5130-sum(fix.SIZES.values()), 9463)
        for key in ("base_index_sha256", "release_id", "base_plan"):
            with self.assertRaises(ValueError):
                fix.guard(dict(plan, **{key: "wrong"}), previous)
        for field, value in (("family", "ac7108"), ("review_group_id", "old")):
            modified = deepcopy(plan)
            modified["replace_groups"][0][field] = value
            with self.assertRaises(ValueError):
                fix.guard(modified, previous)
        with self.assertRaises(ValueError):
            fix.guard(dict(plan, replace_groups=plan["replace_groups"][:-1]), previous)

    def test_inherit_unchanged_groups(self):
        new = fix.hub.read_plan(fix.PLAN)
        old = fix.hub.read_plan(fix.grid.PLAN)
        self.assertEqual(len(new["groups"]), 35)
        files = 0
        for a, b in zip(old["groups"], new["groups"], strict=True):
            f = a["family"]
            self.assertEqual(f, b["family"])
            if f not in fix.FAMILIES:
                self.assertEqual(a, b)
            else:
                self.assertEqual([e["frame_count"] for e in b["media"]], [fix.SIZES[f]]*3)
                self.assertEqual(b["evidence"]["kind"], fix.KIND)
                self.assertEqual(a["evidence"]["kind"], "chapter_padding_revision")
            files += len(b["media"])
        self.assertEqual(files, 79)

    def test_wrong_group_cannot_inherit(self):
        with self.assertRaises(ValueError):
            fix.validate(dict(family="ac7109", evidence=dict(path="p/f/receipt")), {})

    def test_keep_dispatcher_distinct_from_owner(self):
        routes = [dict(base_name="ac7108", kind="187", code_hex=str(i), scene_name=f"ac7108_{i:03}")
                  for i in [1]*10+[2]*10+[3]]
        self.assertEqual(coverage.owner_dispatch(routes, {"ac7109"}), {"ac7108": "ac7109"})
        for wrong in (routes[:-1], routes+[dict(base_name="ac7109")],
                      routes[:-1]+[dict(routes[-1], kind="188")]):
            with self.assertRaises(ValueError):
                coverage.owner_dispatch(wrong, {"ac7109"})
        with self.assertRaises(ValueError):
            coverage.owner_dispatch(routes, {"ac7108", "ac7109"})


if __name__ == "__main__":
    unittest.main()
