import unittest

import numpy as np

from tools.frida_runtime_probe import material_titles_v625 as titles
from tools.frida_runtime_probe import slot_exit_audio_v624 as audio


class ExitReview(unittest.TestCase):
    def test_silence_remainder_and_bad_channels(self):
        quiet = np.zeros((991, 2))
        a = audio.activity(quiet, quiet + 1, 9600, -36)
        self.assertEqual((a["blocks"], a["remainder"], a["active"]), (2, 31, 0))
        self.assertIsNone(a["active_db"])
        self.assertEqual((a["run_first"], a["run_end"]), ("", ""))
        for bad in (quiet[:, 0], quiet[:, :1], quiet + np.nan):
            with self.assertRaises(ValueError):
                audio.power_windows(bad)
        with self.assertRaises(ValueError):
            audio.activity(quiet, quiet[1:], 0, -36)

    def test_band_and_active_run(self):
        x = .02*np.sin(2*np.pi*np.arange(5*480)/48)
        voice = np.column_stack((x, x))
        gain = np.repeat([2, 1, 2, 2, 1], 480)
        info = audio.activity(voice, voice*gain[:, None], 800, -48)
        self.assertEqual((info["active"], info["se_stronger"], info["band_se_stronger"]), (5, 3, 3))
        self.assertEqual((info["longest_ms"], info["run_first"], info["run_end"]), (20, 1760, 2720))
        self.assertEqual(audio.activity(voice, voice, 0, -30)["active"], 0)
        self.assertAlmostEqual(audio.activity(voice, voice*2, 0, -48)["band_db"], 6.021, 3)

    def test_page_time_is_not_file_time(self):
        pages = [(432000, 536000), (536000, 790400)]
        a = audio.partition(432000, 994898, 614400, pages)
        self.assertEqual((a["covered_after"], a["after_pages"], a["covered_frames"]),
                         (176000, 204498, 110))
        self.assertEqual(audio.partition(432000, 994898, 994899, pages)["remaining_samples"], 0)
        self.assertTrue(audio.partition(432000, 994898, 614400, [])["no_page"])
        for t in (535999, 536001):
            with self.assertRaises(ValueError):
                audio.partition(432000, 994898, 614400, [pages[0], (t, 790400)])

    def test_no_assumption_on_missing_next(self):
        e = "actual_next"
        play = dict(event=e, nominal_slots_1="3", delay_ms="0", operation="PLAY", request="1290")
        stop = dict(play, nominal_slots_1="3|9", operation="STOP_MASK", request="75")
        commands = {e: [play, dict(play, nominal_slots_1="8", delay_ms="1")]}
        self.assertEqual(audio.classify_transition(e, "3", commands), ("SAME_SLOT_PLAY", "", "1290"))
        commands[e].append(stop)
        self.assertEqual(audio.classify_transition(e, "3", commands), ("STOP_AT_NEXT_ENTRY", "75", "1290"))
        self.assertEqual(audio.classify_transition(e, "8", commands)[0], "NO_DIRECT_SLOT_COMMAND")
        self.assertEqual(audio.classify_transition("", "8", commands)[0], "END_OF_SELECTOR")
        with self.assertRaises(ValueError):
            audio.classify_transition("other", "9", commands)


class MaterialTitles(unittest.TestCase):
    def test_branch_request_and_bus(self):
        cue = dict(request="1028", operation="PLAY", bus="SE", delay_ms="0",
                   nominal_slots_1="4", label="タイトル花火")
        self.assertEqual(titles.variant(cue, "ac1202"), ("烟花", "hnb"))
        for bad in (dict(bus="BGM"), dict(nominal_slots_1="3"), dict(request="1677"),
                    dict(delay_ms="40"), dict(label="タイトル白")):
            with self.assertRaises(ValueError):
                titles.variant(dict(cue, **bad), "ac1202")

    def test_base_replacement_vs_overlay(self):
        names = {1: {"name": "intro"}, 2: {"name": "hold"}}
        pair = ["intro", "hold"]
        self.assertEqual(titles.members("ac1202", {0}, {0, 1, 2}, names, pair), [1, 2])
        self.assertEqual(titles.members("ac6002", {0}, {1, 2}, names, pair), [1, 2])
        for family, branch in (("ac1202", {1, 2}), ("ac1201", {0, 1}),
                               ("ac6002", {0, 1, 2}), ("ac0931", {0, 1, 2})):
            with self.assertRaises(ValueError):
                titles.members(family, {0}, branch, names, pair)

    def test_no_embedded_audio_or_tv(self):
        values = [dict(embedded="ABSENT", events="evt", context="HAS_VOICE_CONTEXT",
                       material_state="CHECK_MATERIAL_VS_SCENE", catalogue_id="", prior_catalogue="",
                       other_source="False", story_credit="False", render_allowed="False", automatic_merge="False"),
                  dict(bgm_excluded="0", voice="1", se="1", event="evt"),
                  {"sfa_packets": "0", "use_embedded": "False"}]
        titles.sound_guard(*values)
        for i, bad in [(0, {"embedded": "PRESENT"}), (1, {"bgm_excluded": "1"}), (2, {"sfa_packets": "1"}),
                       (0, {"catalogue_id": "M141"}), (0, {"story_credit": "True"}), (1, {"voice": "0"})]:
            attempt = values.copy()
            attempt[i] = dict(values[i], **bad)
            with self.assertRaises(ValueError):
                titles.sound_guard(*attempt)
        for f in titles.PROGRAM:
            titles.require_schedulable(f)
        for f in ["ac0931", "ac7107", "ac7114", "ac7117"]:
            with self.assertRaises(ValueError):
                titles.require_schedulable(f)

    def test_seek_map_rejects_missing_groups_or_gap(self):
        groups = [dict(key=str(i)) for i in range(116)]
        chapters = [dict(start=i, stop=i+1) for i in range(19)]
        chapters[-1].update(start=19, stop=3544)
        with self.assertRaisesRegex(ValueError, "review groups"):
            titles.with_links(groups[:-1], chapters, {})
        with self.assertRaisesRegex(ValueError, "chapter map"):
            titles.with_links(groups, chapters, {})
