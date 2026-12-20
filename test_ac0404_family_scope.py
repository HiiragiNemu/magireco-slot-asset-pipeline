import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac0404_family_scope as p


class FamilyScope(unittest.TestCase):
    def test_group_by_outcome_not_an_assumed_row_offset(self):
        events = {p.ENTRY, p.INSERT}
        grid = []
        for i in range(28):
            event = "ending"+str(i % 14)
            events.add(event)
            middle = p.INSERT if i % 2 == (i // 14) else ""
            grid.append(dict(row=str(i), kind="19", col_0="", col_1=p.ENTRY, col_2=middle, col_3="",
                             col_4=event, col_5="", col_6="", col_7="", col_8="", active_3=middle or p.ENTRY,
                             active_4=event, ticks_between="UNKNOWN"))
        self.assertEqual(len(p.paired_routes(grid[::-1], events)), 14)
        with self.assertRaisesRegex(ValueError, "duplicated"):
            p.paired_routes([grid[0] | {"col_2": ""}, *grid[1:]], events)
        with self.assertRaisesRegex(ValueError, "selector"):
            p.paired_routes([grid[0] | {"col_3": "extra"}, *grid[1:]], events)

    def test_joint_audio_command_does_not_make_se_music(self):
        self.assertEqual(p.sound_policy(dict(bus="BGM", parent="631", request="226",
                                             slot="50", projected="96800")), "EXCLUDE_BGM")
        se = dict(bus="SE", parent="631", request="419", slot="4", nominal="0", projected="0", blocked="False")
        self.assertEqual(p.sound_policy(se), "CHECK_VOICE_OR_SE")
        for bad in ({"slot": "50"}, {"blocked": "True"}, {"bus": ""}, {"projected": "1"}):
            with self.assertRaises(ValueError):
                p.sound_policy(se | bad)

    def test_placeholder_is_not_missing_voice_or_permission_to_invent_one(self):
        self.assertEqual(p.caption_source("yac_008", p.caps.BLANK, None), ("PLACEHOLDER", ""))
        self.assertEqual(p.caption_source("yac_010", "みんなも気を付けて", None)[0], "TEXT_NO_NEW_SOUND")
        self.assertEqual(p.caption_source("fer_004", p.caps.BLANK, "17647_fer_家族会議_よっしゃ"),
                         ("REQUEST_LABEL_DRAFT", "よっしゃ"))
        with self.assertRaisesRegex(ValueError, "missing"):
            p.caption_source("yac_011", "今日はポイントアップデー", None)
        with self.assertRaisesRegex(ValueError, "truncated"):
            p.caption_source("yac_003", p.caps.BLANK, "15994_yac_家族会議_今夜はハンバーグにしまし-")
        with self.assertRaisesRegex(ValueError, "speaker"):
            p.caption_source("fer_008", p.caps.BLANK, "16719_tur_マグカップ_いぇい")

    def test_frame_ids_require_full_contiguous_span(self):
        self.assertEqual(p.containment([2, 1], {"b": [2, 3, 1], "a": [1, 2, 1, 2, 1]}), [("a", 1), ("a", 3)])
        with self.assertRaises(ValueError):
            p.containment([], {})

    def test_sfa_clock_rejects_bad_packets(self):
        with self.assertRaisesRegex(ValueError, "bounds"):
            p.embedded_stream(b"@SFA")
        with self.assertRaisesRegex(ValueError, "envelope"):
            p.embedded_stream(b"")

    def test_lag_and_polarity_with_no_fft_wrap(self):
        y = np.array([3., 2., -4.])
        x = np.r_[0., 0., -y, 0.]
        self.assertEqual(p.detect(x, y), (-1., 2))
        self.assertEqual(p.detect(y, x), (-1., -2))
        with self.assertRaisesRegex(ValueError, "energy"):
            p.detect(x, np.zeros(3))
