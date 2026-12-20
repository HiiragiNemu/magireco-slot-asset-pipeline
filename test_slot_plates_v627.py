import unittest

import numpy as np

from tools.frida_runtime_probe import material_plates_v627 as plates
from tools.frida_runtime_probe import slot_photoshoot_v626 as shoot
from tools.frida_runtime_probe import slot_source_overlap_v628 as overlap


class PlaneComparison(unittest.TestCase):
    def test_equal_colour_different_mask_is_not_same_pair(self):
        state = {}
        pair = "rgb+opaque"
        result = overlap.compare([pair, "rgb+transparent", pair], 0, "a", 3, state)
        self.assertEqual((result["first_pair"], result["repeat_local"]), (2, 1))
        self.assertEqual(result["beyond"], 0)

    def test_nominal_cut_half_open_and_cross_event(self):
        state = {"flash": ("first", 0)}
        counts = overlap.compare(["flash", "new", "new", "tail"], 15, "next", 16, state)
        self.assertEqual((counts["repeat_other"], counts["repeat_local"]), (1, 1))
        self.assertEqual((counts["beyond"], counts["beyond_first"]), (3, 2))
        self.assertEqual(state["flash"], ("first", 0))


class PhotoshootTests(unittest.TestCase):
    def setUp(self):
        a = "ac0910_001"
        self.rows = {str(i): [a, "ac0910_002"] for i in range(37)}
        self.rows["2"] = [a, "ac0910_002", "ac0910_003", "ac0910_004"]
        self.rows["25"] = [a, "ac0910_005", "ac0910_006", "ac0910_007"]
        for i in (20, 21, 22, 35, 36):
            self.rows[str(i)] = [a, "ac0910_002" if i < 35 else "ac0910_005", "ac0910_008"]

    def test_once_with_witnesses(self):
        shots = shoot.program(self.rows)
        self.assertEqual(list(shots.values()), ["2"]*4+["25"]*3+["35"])
        self.assertEqual(shots["ac0910_008"], "35")

    def test_missing_entrance_and_missing_costume(self):
        for row, index in (("9", 0), ("35", -1), ("25", -1)):
            with self.subTest(row=row), self.assertRaises(ValueError):
                copy = {k: list(v) for k, v in self.rows.items()}
                copy[row].pop(index)
                shoot.program(copy)

    def test_final_partial_audio_window_counts(self):
        pcm = np.zeros((2*480+2, 2))
        info = shoot.tail_power(pcm, 2*480)
        self.assertEqual((info["past"], info["partial"], info["above_minus48"]), (2, 2, 0))
        pcm[-1] = 0.1
        self.assertEqual(shoot.tail_power(pcm, 480)["above_minus48"], 1)
        self.assertEqual(shoot.tail_power(pcm, len(pcm)+1)["past"], 0)

    def test_caption_uses_full_glyph_script(self):
        cue = {"first": 1167, "end": 1243, "ja": shoot.SCRIPT, "zh": "和我签订契约，成为魔法少女吧！"}
        srt = shoot.subtitles(cue)
        self.assertIn("00:00:38,900 --> 00:00:41,433", srt["ac0910_EDL_ONLY__ja.srt"])
        self.assertIn("魔法少女になりなさい", srt["ac0910_EDL_ONLY__ja.srt"])
        self.assertIn("和我签订契约，\n成为魔法少女吧！", srt["ac0910_EDL_ONLY__zh.srt"])
        with self.assertRaises(ValueError):
            shoot.subtitles(dict(cue, ja=shoot.SCRIPT[:-4]+"-"))


class PlateCatalogTests(unittest.TestCase):
    def setUp(self):
        core = dict(identity="s", path="plate.mp4", owner="ac2102", mp4_sha256="hash",
                    alpha_sha256="alpha", frames="60", name="plate")
        self.raw = dict(core, disposition="NO_NAMED_EDGE_CHECK_DYNAMIC_OR_UNUSED", type3="[]",
                        hosts="[]", same_usm="[]", color_sha256="c", visual_sha256="vis", raw_sha256="raw")
        self.row = dict(core, events="", catalogue_id="", material_state="NO_EVENT_PLACEMENT",
                        render_allowed="False", story_credit="False", embedded="ABSENT",
                        source_decision=self.raw["disposition"], visual_sha256="vis")
        self.link = dict(core, events="", refs="0", sfa_packets="0", use_embedded="False",
                         color_sha256="c", raw_sha256="raw")

    def test_piece_and_chapter_counts(self):
        seq = list(plates.sequence())
        self.assertEqual(len(set(x[1] for x in seq)), len(seq))
        self.assertEqual(sum(not x[-1] for x in seq), 16)
        for key, n, chapters in (("M146", 10, 5), ("M147", 12, 6), ("M148", 27, 8)):
            selected = [x for x in seq if x[0] == key]
            self.assertEqual((len(selected), len(set(x[2] for x in selected))), (n, chapters))
            self.assertNotIn("__", plates.stem(key))

    def test_no_assumption_on_unplaced_sources(self):
        plates.guard(self.row, self.raw, self.link, [])
        for bad in (dict(story_credit="True"), dict(embedded="SIGNAL"), dict(catalogue_id="M127"),
                    dict(material_state="BLOCKED_OR_EXCLUDED"), dict(events="ac4901_001")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plates.guard(dict(self.row, **bad), self.raw, self.link, [])

    def test_host_does_not_confer_route(self):
        scope = "HOST_WITHOUT_DIRECT_TYPE3_CHECK_NESTING_OR_SELECTION"
        row = dict(self.row, source_decision=scope)
        raw = dict(self.raw, hosts='["light"]', disposition=scope)
        plates.guard(row, raw, self.link, ["light"])
        for bad in (dict(hosts="[]"), dict(type3='["1:ac2102"]'), dict(same_usm='["other"]')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plates.guard(row, dict(raw, **bad), self.link, ["light"])

    def test_mismatch_and_audio(self):
        for bad in (dict(sfa_packets="1"), dict(refs="1"), dict(use_embedded="True"),
                    dict(mp4_sha256="wrong"), dict(alpha_sha256="wrong")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plates.guard(self.row, self.raw, dict(self.link, **bad), [])
