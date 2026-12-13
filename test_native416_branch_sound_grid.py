import unittest

import numpy as np

from tools.frida_runtime_probe import audit_native416_branch_sound_grid as grid


class BranchSoundTests(unittest.TestCase):
    def sample(self, order):
        keys = ["p", "b@p", "q", "b@q"]
        c, edits, cues, pages = [], [], [], []
        for j, u in enumerate(keys):
            name = u.split("@")[0]
            a = 2*j
            c.append(dict(event=name, unit_id=u, start_frame=a, end_frame_exclusive=a+2,
                          underlay_event=u[2:] if "@" in u else ""))
            k = order.index(u)
            edits.append(dict(unit=u, old_start=a, old_end=a+2, proposed_start=2*k,
                              proposed_end=2*k+2, old_position=j+1, proposed_position=k+1, approved="False"))
            if name == "b":
                start = a*1600+3
                cues.append(dict(unit=u, chapter=j+1, bus="VOICE", request=7, sound_id=42,
                                 destination_sample=start, samples=1599, source="path", sha256="sha"))
                pages.append(dict(unit=u, event=name, page=j, request=7, start_sample=start,
                                  new_start=a, new_end=a+2, recording="sha", ja="声", zh="声音"))
        pcm = np.arange(8*3200, dtype="<f4").reshape(-1, 2)
        return c, edits, pcm, cues, pages

    def test_paired_order_and_sample_drift(self):
        args = self.sample(["q", "b@q", "p", "b@p"])
        result, cues, text, digest = grid.retime(*args)
        self.assertNotEqual(digest, grid.sha(args[2]))
        self.assertEqual([c["unit"] for c in cues], ["b@q", "b@p"])
        self.assertEqual([c["start"] for c in cues], [3203, 9603])
        self.assertEqual([t["original_page"] for t in text], [3, 1])
        self.assertEqual([x["event"] for x in result], ["q", "b", "p", "b"])

    def test_underlay_cannot_be_taken_from_edited_neighbour(self):
        with self.assertRaises(ValueError):
            grid.retime(*self.sample(["p", "b@q", "q", "b@p"]))
        args = self.sample(["p", "b@p", "q", "b@q"])
        args[-1][1]["event"] = "p"
        with self.assertRaises(ValueError):
            grid.retime(*args)

    def test_editorial_coordinates_do_not_approve_a_render(self):
        args = self.sample(["p", "b@p", "q", "b@q"])
        args[1][1]["approved"] = "True"
        with self.assertRaises(ValueError):
            grid.retime(*args)
        args[1][1].update(approved="False", proposed_start=3)
        with self.assertRaises(ValueError):
            grid.retime(*args)

    def test_bound_variant_requires_explicit_background(self):
        args = self.sample(["p", "b@p", "q", "b@q"])
        args[0][1].pop("underlay_event")
        with self.assertRaises(ValueError):
            grid.retime(*args)

    def test_subframe_stagger_cannot_be_moved_to_nearest_frame(self):
        c = dict(unit="a", event="a", start_frame=9, end_frame_exclusive=36)
        sources, clips = [], []
        for sid, start in ((1005, 34080), (1036, 34512)):
            sources.append((sid, sid, "SE", start, "file"))
            clips.append(dict(unit="a", start=start+14400, end=start+14401,
                              request=sid, sound=sid, bus="SE", source="file"))
        self.assertEqual(grid.check_mix(25, [c], clips, {"a": sources}, []), 1)
        clips[1].update(start=clips[0]["start"])
        with self.assertRaises(ValueError):
            grid.check_mix(25, [c], clips, {"a": sources}, [])

    def test_single_sample_or_caption_crossing_a_cut_blocks_trimming(self):
        b = [dict(group=25, unit="button", button_cut_frames="84")]
        c = [dict(unit="button", start_frame=0, old_start=0, old_end=88)]
        clips = [dict(unit="button", bus=bus, start=0, end=2000, source="a") for bus in ("SE", "VOICE")]
        pages = [dict(unit="button", ja="声", zh="声音", start=0, end=30)]
        samples = np.zeros((88*1600, 2), np.float32)
        self.assertFalse(grid.button_tails(25, b, c, clips, pages, samples)[0]["cut_permitted"])
        samples[84*1600, 1] = 0.005
        with self.assertRaises(ValueError):
            grid.button_tails(25, b, c, clips, pages, samples)
        samples.fill(0)
        pages[0]["end"] = 85
        with self.assertRaises(ValueError):
            grid.button_tails(25, b, c, clips, pages, samples)

    def test_coded_noise_is_not_a_new_frame_and_not_a_graph_clone(self):
        raw = np.full((5, grid.br.old.FRAME), 56, np.uint8)
        shown = raw.copy()
        shown[-1, 0] += 1
        row = grid.classify_tail(raw, raw, shown, 2, False, True)
        self.assertEqual(row["graph_tail"], "CLONED_BUTTON")
        self.assertEqual(row["coded_tail_distinct"], 2)
        with self.assertRaises(ValueError):
            grid.classify_tail(shown, raw, shown, 2, False, True)

    def test_black_or_underlaid_tail_has_one_unaligned_tick(self):
        yuv = np.full((6, grid.br.old.FRAME), 150, np.uint8)
        for fill, state in ((16, "CLEAR"), (25, "FROZEN_PRIOR")):
            old = yuv.copy()
            first = yuv.copy()
            first[2:] = old[3:] = fill
            row = grid.classify_tail(old, first, old, 2, fill > 20, False)
            self.assertEqual((row["graph_tail"], row["extra_pts_ticks"]), (state, 1))
            with self.assertRaises(ValueError):
                grid.classify_tail(old, first, old, 2, fill <= 20, False)
            with self.assertRaises(ValueError):
                grid.classify_tail(first, first, first, 2, fill > 20, False)


if __name__ == "__main__":
    unittest.main()
