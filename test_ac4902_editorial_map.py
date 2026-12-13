import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac4902_editorial_map as m


class EditorialMapTests(unittest.TestCase):
    def test_same_color_different_alpha_is_different_content(self):
        a = [("A", "B"), ("X", "A"), ("A", "B")]
        b = [("A", "B"), ("X", "C"), ("A", "B")]
        self.assertEqual(m.common(a, b, 0, 0), 2)
        self.assertEqual(m.common(a, b, 3, 0), 3)
        self.assertEqual(m.common(a, a, 1, 2), 2)
        for invalid in (a[:2], [None]+a[1:]):
            with self.assertRaises(ValueError):
                m.common(a, invalid, 0, 0)

    def test_cue_one_sample_over_boundary_protects_frame(self):
        row = dict(unit="a", start_frame=10, end_frame_exclusive=110)
        scene = dict(non_movie_text_z2d_nodes=[], runtime_symbolic_node_occurrences=0)
        cues = [dict(unit="a", end=15*1600+1)]
        self.assertEqual(m.fences(row, cues, [], scene), 6)
        self.assertEqual(m.fences(row, cues, [dict(unit="a", end=27)], scene), 17)
        scene["non_movie_text_z2d_nodes"].append(dict(event_global_end_frame_inclusive=20))
        self.assertEqual(m.fences(row, cues, [], scene), 21)
        scene["runtime_symbolic_node_occurrences"] = 1
        self.assertEqual(m.fences(row, cues, [], scene), 100)

    def test_activity_after_button_never_discarded(self):
        a = [1]*96+[None]*4
        pcm = np.zeros((100*1600, 2), "<f4")
        cues = [(450, "SE", 0, 321), (8209, "VOICE", 0, 66346)]
        p = [(8209, 0, 96, "押して！", "按下去！")]
        ref = m.button_key(a, pcm, cues, p)
        self.assertNotEqual(ref, m.button_key(a, pcm, cues, [(8209, 0, 96, "changed")]))
        with self.assertRaises(ValueError):
            m.button_key(a[:-1]+[1], pcm, cues, p)
        with self.assertRaises(ValueError):
            m.button_key(a, pcm, cues, [(8209, 0, 97)])
        pcm[-1, 1] = 1e-9
        with self.assertRaises(ValueError):
            m.button_key(a, pcm, cues, p)

    def test_empty_primary_requires_bound_secondary(self):
        e = m.BUTTON
        cuts, scenes = {}, []
        for kind, name, source, count, nodes in (("primary", e, e, 299, []),
                ("secondary", "CB_mokyu", "ac8002_013", 96, ["btn"])):
            cuts[kind] = dict(cut=source, scene=name, cut_frames=count, cut_offset=0)
            scenes.append(dict(name=name, cuts=[dict(cut_name=source, instance_offset_frames=0,
                          cut_start_frame=0, cut_end_frame=count-1, node_count=len(nodes), nodes=nodes)]))
        m.verify_empty(e, cuts, dict(scenes=scenes), 299)
        scenes[0]["cuts"][0]["nodes"] = ["real_layer"]
        with self.assertRaises(ValueError):
            m.verify_empty(e, cuts, dict(scenes=scenes), 299)

    def test_representative_preserves_other_unit_silence(self):
        rows = [dict(unit=e, start_frame=i*4, end_frame_exclusive=i*4+4) for i, e in enumerate("abc")]
        seq = {k: [(i,), (2,), (3,), (4,)] for k, i in zip("abc", (1, 7, 8))}
        scenes = {k: dict(non_movie_text_z2d_nodes=[], runtime_symbolic_node_occurrences=0) for k in seq}
        cues = [dict(unit="a", end=3200)]
        pages, cursor = [], 12
        for key, n in m.TAILS.items():
            seq[key] = [(1,)]*96+[()]*n
            scenes[key] = scenes["a"]
            rows.append(dict(unit=key, start_frame=cursor, end_frame_exclusive=cursor+96+n))
            for req, bus in ((450, "SE"), (8209, "VOICE")):
                cues.append(dict(unit=key, request=req, start=cursor*1600, end=cursor*1600+800,
                                 bus=bus, source="test", sound=req))
            pages.append(dict(unit=key, request=8209, start=cursor, end=cursor+96,
                              ja="JP", zh="ZH", recording="test"))
            cursor += 96+n
        pcm = np.zeros((cursor*1600, 2), "<f4")
        keep, cuts, proof, _ = m.trim(rows, seq, cues, pages, scenes, pcm)
        self.assertEqual([keep[k] for k in "abc"], [4, 2, 2])
        self.assertEqual([x["witness"] for x in cuts], ["a", "a"])
        self.assertEqual(len(proof), 4)
        pcm[3201, 0] = .001
        with self.assertRaises(ValueError):
            m.trim(rows, seq, cues, pages, scenes, pcm)


if __name__ == "__main__":
    unittest.main()
