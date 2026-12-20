from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.frida_runtime_probe import build_native416_guide_delivery as d


class DeliveryTests(unittest.TestCase):
    def test_paths_exclude_held_quarantine_and_traversal(self):
        x = dict(group=41, family="ac0912", title="动作", content_type="gameplay_effect")
        self.assertEqual(d.relative(x, "ja"), Path("JP/gameplay_effect/41_动作__ja.mp4"))
        self.assertEqual(d.relative(dict(x, content_type="material"), "material"), Path("MATERIAL/41_动作.mp4"))
        for change in (dict(group=28), dict(family="ac6004"), dict(family="ac1102"), dict(title="..\\x"),
                       dict(title="test\n#EXTINF"), dict(content_type="material"), dict(content_type="../test")):
            with self.assertRaises(ValueError):
                d.relative(dict(x, **change), "zh")

    def test_publication_rejects_lookalike_copies_and_extras(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            src, dest = root/"old", root/"dest"
            src.write_bytes(b"mp4")
            rel = Path("ZH/story/09_1__zh.mp4")
            docs, links = {"index": b"only"}, {rel: src}
            d.publish(dest, docs, links, "dry-run")
            self.assertFalse(dest.exists())
            d.publish(dest, docs, links, "save")
            d.publish(dest, docs, links, "verify")
            self.assertTrue((dest/rel).samefile(src))
            (dest/"extra").write_bytes(b"unexpected")
            with self.assertRaisesRegex(ValueError, "unexpected"):
                d.publish(dest, docs, links, "save")
            clone = root/"clone"
            (clone/rel.parent).mkdir(parents=True)
            (clone/rel).write_bytes(src.read_bytes())
            (clone/"index").write_bytes(b"only")
            with self.assertRaisesRegex(ValueError, "hardlink"):
                d.publish(clone, docs, links, "verify")
            self.assertEqual(src.read_bytes(), b"mp4")

    def test_caption_and_sound_qa_do_not_auto_approve(self):
        signals = dict(weak=[], visible=2350)
        report = dict(strict_no_bgm=True, edit_digest=d.guide.V442, caption_revision="sqb_speaker_r3",
                      audio=dict(timings=[dict(lag_samples=0)]*202), publishable=False, human_approved=False,
                      runtime_exact=False, exhaustive=False, frames=d.guide.edit.N, chapters=list(range(50)),
                      sidecars={f"ac0912__{x}.srt": "a"*64 for x in ("zh", "ja")},
                      checks={k: dict(aac="a", pts=dict(pts_sha256="p"), signals=signals) for k in d.guide.FILES})
        d.guide_checks(report)
        for delta in (dict(human_approved=True), dict(exhaustive=True), dict(strict_no_bgm=False),
                      dict(audio=dict(timings=[dict(lag_samples=1)]*202)), dict(sidecars={})):
            with self.assertRaises(ValueError):
                d.guide_checks(dict(report, **delta))
        signals["weak"] = [574]
        with self.assertRaises(ValueError):
            d.guide_checks(report)
