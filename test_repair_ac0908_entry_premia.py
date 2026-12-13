import unittest
from unittest.mock import patch

import numpy as np

from tools.frida_runtime_probe import repair_ac0908_entry_premia as fix


class EntryPremia(unittest.TestCase):
    @staticmethod
    def video():
        return [dict(pts=i*512, dts=(i-2)*512, duration=512, data_hash=str(i),
                     flags="K_" if i in {0, 165, 3237, 3421} else "__") for i in range(3915)]

    def test_reencoded_ranges_only(self):
        before = self.video()
        after = self.video()
        for i in (0, 164, 3237, 3416, 3417, 3420):
            after[i]["data_hash"] = "replacement"
        self.assertEqual(fix.untouched(before, after), 3566)
        for i in (165, 3236, 3421, 3914):
            bad = self.video()
            bad[i]["data_hash"] = "changed"
            with self.assertRaises(ValueError):
                fix.untouched(before, bad)

    def test_unsafe_gop_or_short_track(self):
        for n, patch_values in ((3421, dict(flags="__")), (165, dict(pts=0)), (3277, dict(pts=512))):
            bad = self.video()
            bad[n].update(patch_values)
            with self.assertRaises(ValueError):
                fix.check_packets(bad)
        with self.assertRaises(ValueError):
            fix.check_packets(self.video()[:-1])

    def test_edited_caption_only_in_voice_range(self):
        # Use an inexpensive broadcast for the clean frames, no local assets.
        clean = np.broadcast_to(np.uint8(0), (180, fix.rev.Y))
        text = np.zeros_like(clean)
        text[6:65, -350:] = 200
        self.assertEqual(fix.check_caption(text, clean, text, "zh")["active"], 59)
        with self.assertRaises(ValueError):
            fix.check_caption(text, clean, clean, "none")
        leaked = text.copy()
        leaked[65] = text[64]
        with self.assertRaises(ValueError):
            fix.check_caption(leaked, clean, text, "ja")

    def test_middle_sprite_forbidden_even_in_active_range(self):
        clean = np.zeros((180, fix.rev.Y), np.uint8)
        sub = np.zeros_like(clean)
        sub[6:65, -350:] = 200
        two = sub.copy()
        two.reshape(-1, 232, 416)[6:36, 106:125, 113:295] = 210
        with self.assertRaises(ValueError):
            fix.check_caption(two, clean, sub, "zh")

    def test_chapter_tags_and_timing(self):
        rows = [dict(start_time=str(i), end_time=str(i+1), tags=dict(title=str(i))) for i in range(14)]
        plan = [dict(start_frame=i*30, end_frame_exclusive=(i+1)*30) for i in range(14)]
        fix.chapter_check(rows, rows, plan)
        for bad in [rows[1:], rows[::-1], rows[:-1]+[dict(rows[-1], end_time="13.960")]]:
            with self.assertRaises(ValueError):
                fix.chapter_check(rows, bad, plan)

    def test_encoder_headers_must_match(self):
        with patch.object(fix.subprocess, "check_output", return_value=b'{"streams":[{"extradata_hash":"wrong"}],"packets":[]}'):
            with self.assertRaises(ValueError):
                fix.packets("wrong.mp4")


if __name__ == "__main__":
    unittest.main()
