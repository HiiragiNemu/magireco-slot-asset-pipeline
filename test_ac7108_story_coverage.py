import struct
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac7108_story_coverage as story


class StoryCoverage(unittest.TestCase):
    def test_story_signal_is_not_a_card_trigger_or_an_implicit_stop(self):
        raw = (struct.pack("<i", 40)+b"\x09Callback\0\0\0"+bytes.fromhex("3b083a39855a27a8")
               +struct.pack("<9i", -1, -1, 0, 0, 0, 256, 0, 1, 0)
               +struct.pack("<5Ifi", 5, 0x90052, 0, 0, 1, 449, 0)+b"\x09callSign\0\0\0"
               +bytes.fromhex("253af8c01d7ca478")+struct.pack("<ii", 1, 2)+b"\x05@MSR\0\0\0")
        reader = story.proj.nodes.Reader(raw+b"next", 0)
        self.assertIsNone(story.proj.call_sign(reader, ("@MSR", 449), 2550, story=True))
        self.assertEqual(reader.fixed(4), b"next")
        for record, story_flag, frame in [(raw, False, 449), (raw.replace(b"@MSR", b"@TG1"), True, 449),
                                          (raw.replace(struct.pack("<f", 449), struct.pack("<f", 450)), True, 450)]:
            with self.assertRaises(ValueError):
                story.proj.call_sign(story.proj.nodes.Reader(record, 0), ("@MSR", frame), 2550, story=story_flag)

    def test_no_implicit_large_container(self):
        raw = (struct.pack("<i", 8)+b"\x082DLayer\0\0\0\0"+struct.pack("<2I7i", 1, 2, -1, -1, 0, 0, 0, 256, 6)
               +bytes(8))
        for count in (None, 5, 7):
            with self.assertRaises(ValueError):
                story.proj.container(story.proj.nodes.Reader(raw, 0), 8, story_captions=count)
        self.assertEqual(story.proj.container(story.proj.nodes.Reader(raw, 0), 8, story_captions=6)[2], 6)

    def test_rows_are_cells_not_repetitions(self):
        def cell(i, j, e):
            return dict(row_index=i, selector_raw=j, scene_name=e, base_name="ac7108",
                        code_ascii_le=story.alias.TABLE[e][0], kind="187")
        rows = [cell(i, 0, story.EVENTS[i//10]) for i in range(20)]+[cell(19, 5, story.EVENTS[2])]
        self.assertEqual([len(x.split("|")) for x in story.route_grid(rows)], [10, 10, 1])
        for bad in (rows[:-1], rows+rows[:1], rows[:-1]+[dict(rows[-1], base_name="ac7109")]):
            with self.assertRaises(ValueError):
                story.route_grid(bad)

    def test_parent_start_mandatory_and_name_must_agree(self):
        v = dict(event="a", cut="b", host="child", code="1_2_say_s", request="k", bus="VOICE",
                 parent_first=162, parent_end=218, child_callback="0", predicted_sample=162*1600, text_ja="s")
        site = dict(event="a", cut="b", host="child", scene_frames=30, loop_frame=0, host_sha256="h",
                    key=dict(fields=[162, 217, 162, 191, 162, 191, -1], flags=[0, 1, 0], offset=88))
        cue = dict(z2d_name="child", sound_request_id="k", sound_request_match_count="1",
                   sound_code_name=v["code"], exec_frame="0")
        text = dict(cue, sound_request_code_name=v["code"], speaker_code="say", display_text_lines="s")
        self.assertEqual(story.parent_cue("child", site, cue, text, v, 0)["parent_end"], 218)
        for change, caption, t in [(dict(predicted_sample=0), text, 0), (dict(parent_first=0), text, 0),
                                   ({}, dict(text, speaker_code="hom"), 0), ({}, text, 1)]:
            with self.assertRaises(ValueError):
                story.parent_cue("child", site, cue, caption, dict(v, **change), t)

    def test_second_suffix_only_zero_audio_and_no_new_frame(self):
        keys = list(range(2550))
        keys[2009:] = keys[959:1500]
        pcm = np.zeros((2550*story.SPF, 2), dtype=np.float32)
        pcm[959*story.SPF, 0] = .1
        self.assertEqual(story.prune(keys, 2009, pcm, 2403841, 439)["length"], 541)
        for bound, caption in ((2009*story.SPF+1, 439), (2403841, 2010)):
            with self.assertRaises(ValueError):
                story.prune(keys, 2009, pcm, bound, caption)
        with self.assertRaises(ValueError):
            story.prune(keys[:-1]+["different"], 2009, pcm, 2403841, 439)
        pcm[-1, 1] = 1e-9
        with self.assertRaises(ValueError):
            story.prune(keys, 2009, pcm, 2403841, 439)


if __name__ == "__main__":
    unittest.main()
