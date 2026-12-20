"""Small, offline checks: no repository media or device required."""
import unittest

from tools.frida_runtime_probe import slot_shared_effect_windows_v641 as fx
from tools.frida_runtime_probe import slot_delivery_balance_v642 as b


def fixture(key=fx.PRE, limit=145):
    sha, duration, first, loop = fx.FILES[key]
    base = dict(host=key, address="0x1", event="demo_001", family="demo", role="primary",
                cut="demo_001", cut_frames=str(limit))
    host = dict(base, start="0", sha256=sha, frames=str(duration), loop="60", layers="4",
                status="STRUCTURAL_KEY", calls="0", layout_delta="0", cut_offset="0")
    layers, by_name = [], {}
    for i, suffix in enumerate(["_add", "_LP_add" if key.startswith("ac1204_") else "_add_LP", "", "_LP"]):
        name = key + suffix
        start, end = (60, duration) if i % 2 else (0, 60)
        frames = str(end - start)
        identity = ("", "", first, loop)[i]
        layers.append(dict(base, source=name, authored=name, element=hex(0x70000000+i),
                           first=str(start), end=str(end), layout_frames=frames, opacity="1.0",
                           blend="2" if i < 2 else "0", identity=identity, width="192", height="320",
                           source_frames=frames, status="NO_TABLE_NAME" if i < 2 else "STRUCTURAL_KEY"))
        if i >= 2:
            by_name[name] = dict(identity=identity, frames=frames, dims="192x320")
    return host, layers, by_name


class Windows(unittest.TestCase):
    def test_three_edits(self):
        for limit in [145, 151, 180]:
            x = fx.project(*fixture(limit=limit))
            self.assertEqual((x["inside_intro"], x["inside_lp"]), (60, limit-60))
            self.assertEqual(x["outside_first_pass"], 260-limit)
            self.assertFalse(any(x[k] for k in ("render", "loop_inferred", "substitute", "remap_observed")))

    def test_short_parent(self):
        x = fx.project(*fixture(limit=20))
        self.assertEqual((x["inside_intro"], x["inside_lp"]), (20, 0))

    def test_extra_time_not_auto_looped(self):
        x = fx.project(*fixture("ac1204_sub_EF_S", 260))
        self.assertEqual((x["remaining_after_first_pass"], x["inside_lp"]), (140, 60))
        self.assertEqual(x["evidence"], "INDEX_ABSENCE_ONLY")
        self.assertFalse(x["loop_inferred"])

    def test_absence_does_not_transfer(self):
        for key in fx.FILES:
            env = fixture(key)
            self.assertEqual(fx.project(*env)["evidence"] == "EXACT_NAME_UNLOADABLE", key == fx.PRE)
            env[2][key + "_add"] = {}
            with self.assertRaises(ValueError):
                fx.project(*env)

    def test_provenance(self):
        for field in ("sha256", "calls", "role", "cut_offset", "layers"):
            host, layers, by_name = fixture()
            host[field] = "2"
            with self.assertRaises(ValueError):
                fx.project(host, layers, by_name)

    def test_order_and_identity(self):
        host, layers, by_name = fixture()
        self.assertEqual(fx.project(host, layers, by_name), fx.project(host, list(reversed(layers)), by_name))
        for field in ("event", "first", "end", "element", "identity", "blend", "opacity", "source_frames"):
            altered = layers[:]
            altered[2] = dict(altered[2], **{field: "1"})
            with self.assertRaises(ValueError):
                fx.project(host, altered, by_name)

    def test_bounds(self):
        for span in ((1, 1, 8), (0, 1, 0), (-1, 3, 5), (10, 5, 50)):
            with self.assertRaises(ValueError):
                fx.intersect(*span)


def preview(k, **fields):
    item = dict(identity=k, index=k, name="item" + k, status="ON_SHELF", frames="30", dims="416x232",
                frame_sequence="a"*64, source_sha256="b"*64, audio="ABSENT")
    item.update(fields)
    return item


class Balance(unittest.TestCase):
    def setUp(self):
        self.material = dict(category="material", group="U145", title="转场", edition="material",
                             family="ac4906", frames="30", dimensions="208x120", sha256="d",
                             path="U145.mp4", technical_qa="PASS", auto_upload="False", human_record="pending")
        self.frame = dict(id="U145", name="A", batch="old13", first="0", frames="30",
                          source_sha256="x", frame_sequence="a"*64, dims="208x120/yuv420p")

    def test_legacy_and_current_are_disjoint(self):
        b.partitions([self.frame], {}, {"U145": self.material})
        with self.assertRaises(ValueError):
            b.partitions([self.frame], {"U145": self.material}, {})
        with self.assertRaises(ValueError):
            b.partitions([self.frame], {"U145": self.material}, {"U145": self.material})

    def test_no_repeated_whole_picture_between_editions(self):
        with self.assertRaisesRegex(ValueError, "repeated whole"):
            b.partitions([self.frame, dict(self.frame, id="M145", name="B", batch="v640", source_sha256="y")],
                         {"M145": self.material}, {"U145": self.material})

    def test_no_trim_or_resize(self):
        for k, v in (("first", "1"), ("frames", "29"), ("dims", "416x232/yuv420p")):
            with self.assertRaises(ValueError):
                b.partitions([dict(self.frame, **{k: v})], {}, {"U145": self.material})

    def test_preserve_one_second_without_language(self):
        self.assertEqual(b.catalog([self.material], set())[0]["frames"], 30)
        for k, v in (("path", "U145__none.mp4"), ("edition", "zh"), ("auto_upload", "True"),
                     ("technical_qa", "pending"), ("family", "ac6004+ac4906")):
            with self.assertRaises(ValueError):
                b.catalog([dict(self.material, **{k: v})], {"ac6004"})

    def test_language_tracks_count_once(self):
        trio = [dict(self.material, category="story", group="S01", dimensions="416x232", edition=k,
                     sha256=k, human_record=k) for k in ("ja", "zh", "none")]
        x, = b.catalog(trio, set())
        self.assertEqual((x["files"], x["frames"], x["kind"]), (3, 30, "trial"))
        self.assertFalse(x["new_approval"])
        for bad in (trio[:2], trio + [trio[0]], [*trio[:2], dict(trio[2], frames="29")]):
            with self.assertRaises(ValueError):
                b.catalog(bad, set())

    def test_no_hash_is_not_a_match(self):
        rows = [preview(k, source_sha256="", frame_sequence="") for k in ("1", "2")]
        self.assertEqual(b.alias_map(b.index(rows, "identity"), {}, set()), {})
        with self.assertRaises(ValueError):
            b.same_preview(*rows)

    def test_prefer_cut_not_lowest_number(self):
        rows = [preview("1"), preview("2")]
        self.assertEqual(b.alias_map(b.index(rows, "identity"), {"item2"}, {"1"}),
                         {"1": ("2", "IDENTICAL_MP4")})

    def test_picture_only_requires_silent_alias_and_same_geometry(self):
        a, t = preview("1", source_sha256="a"*64), preview("2")
        self.assertEqual(b.same_preview(a, t), "PICTURE_ONLY")
        for field, new in (("audio", "UNKNOWN"), ("frame_sequence", "other"), ("dims", "16x16"), ("frames", "29")):
            with self.assertRaises(ValueError):
                b.same_preview(dict(a, **{field: new}), t)

    def test_alias_cycles_rejected(self):
        rows = [preview("1", status="MATCH_OTHER_PICTURE", canonical="2"),
                preview("2", status="MATCH_OTHER_PICTURE", canonical="1")]
        with self.assertRaises(ValueError):
            b.alias_map(b.index(rows, "identity"), {}, set())


if __name__ == "__main__":
    unittest.main()
