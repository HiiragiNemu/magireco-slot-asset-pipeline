import unittest

from tools.frida_runtime_probe import audit_native416_collection_layers as audit


class LayersTest(unittest.TestCase):
    def test_overlapping_pages_are_not_double_counted(self):
        self.assertEqual(4, audit.count_overlap(10, 15, [(9, 12), (10, 14), (15, 16)]))
        self.assertEqual(0, audit.count_overlap(10, 15, [(0, 10), (15, 20)]))

    def test_local_windows_do_not_bleed_to_neighbour(self):
        span = dict(event="a", first="15", end="18", out="12", out_end="15")
        ch = {"a": dict(first="12", out="9", out_end="15")}
        effects = [dict(event="a", first=5, end=6), dict(event="b", first=0, end=10)]
        page = dict(event="a", first=12, end=15, voice_first=12*1600, voice_end=13*1600+1)
        result, = audit.map_edits([span], ch, effects, [page], [])
        self.assertEqual((1, 3, 2), (result["effect"], result["caption"], result["voice_range"]))
        with self.assertRaises(ValueError):
            audit.map_edits([dict(span, first="14")], ch, effects, [page], [])

    def test_parent_key_is_not_child_zero(self):
        ch = dict(group=7, event="a", first=32, out=20, out_end=60)
        host = dict(role="primary", status="STRUCTURAL_KEY", host="cap", sha256="key",
                    key_offset="5", fields="[1, 3]", flags="[0]", start="1")
        cb = dict(host="cap", event="a", request="7", predicted_frame=1, bus="VOICE", type3_sha256="p",
                  motion=dict(offset=5, fields=[1, 3], flags=[0]))
        ref = dict(chunks=dict(cap=dict(sha256="key")))
        cue = dict(event="a", request="7", bus="VOICE", new_start=33600, new_end=35000, samples=1400)
        page = dict(host="cap", event="a", requests="7", page=2, first=33, start=33, end=34, stop=36,
                    basis="PARENT_STATIC_KEY")
        pair = [dict(edition=k, event="a", page=2, first=21, end=22, text="x") for k in ("ja", "zh")]
        self.assertEqual(21, audit.bind_voice(ch, host, cb, ref, cue, page, pair)["first"])
        for c, p, subs in [(dict(cue, new_start=32000), page, pair), (cue, dict(page, basis="child"), pair),
                           (cue, page, pair[:1]), (cue, page, pair[:1]*2)]:
            with self.assertRaises(ValueError):
                audit.bind_voice(ch, host, cb, ref, c, p, subs)


if __name__ == "__main__":
    unittest.main()
