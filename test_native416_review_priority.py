from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.frida_runtime_probe import build_native416_review_priority as p
from tools.frida_runtime_probe import numbered_story_policy as policy
from tools.frida_runtime_probe import build_ac7108_story_review as double
from tools.frida_runtime_probe import build_native416_story_clock_review as singles
from tools.frida_runtime_probe import repair_native416_story_digest as old
from tools.frida_runtime_probe import build_sp_story_chapter_reviews as sp


class PriorityTest(unittest.TestCase):
    def test_story_is_a_layout_not_a_resolution_or_prefix(self):
        for family in ("ac7118", "ac7206", "ac0908", "ac7114"):
            self.assertIsNone(policy.classify(family, title_card="剧情 story"))
        self.assertIsNone(policy.classify("ac7118", title_card="STORY 20", intro_and_inset=False))
        self.assertEqual(policy.PENDING, policy.classify("ac7111"))
        self.assertEqual(policy.PENDING, policy.classify("other", title_card="AT_story11"))
        self.assertEqual(policy.DEFERRED, policy.classify("other", title_card="STORY #12", intro_and_inset=True))
        self.assertEqual(len(policy.STORIES), 8)
        self.assertEqual(policy.STORIES["39"], ("ac7108", "ac7109"))

    def test_render_block_before_any_file_access(self):
        for f in policy.HELD:
            with self.assertRaisesRegex(ValueError, policy.DEFERRED):
                sp.build_chapter(f, [], out_root=None, layout=None, font_path=None, source_snapshots=[],
                                 ffmpeg="", ffprobe="", overwrite=False)
        for mod, mode in ((singles, "save"), (old, "build"), (double, "save")):
            with self.assertRaisesRegex(ValueError, policy.DEFERRED):
                mod.run(None, mode)
        with self.assertRaisesRegex(ValueError, policy.DEFERRED):
            singles.one(None, "ac7107", "save")

    def test_bind_by_owner_and_hash_not_just_name(self):
        cards, outputs, groups = [], [], {}
        for key, (dispatch, owner) in policy.STORIES.items():
            cards.append(dict(group=key, dispatch=dispatch, family=owner))
            media = {}
            for lang in ("ja", "zh", "none"):
                media[lang] = dict(hash=lang+key)
                outputs.append(dict(group=key, owner=owner, edition=lang, sha256=lang+key))
            groups[key] = dict(group=key, families=[owner], media=media, frames=30452 if key=="39" else 1)
        for i in range(22):
            groups[i] = dict(group=str(50+i), families=["ac7118"], frames=95401 if not i else 1)
        a, b = p.partition(groups, cards, outputs)
        self.assertEqual((len(a), len(b)), (22, 8))
        outputs[-1]["sha256"] = "drift"
        with self.assertRaisesRegex(ValueError, "story file mismatch"):
            p.partition(groups, cards, outputs)
        with self.assertRaisesRegex(ValueError, "ownership"):
            p.partition(groups, cards[:-1], outputs)

    def test_timing_and_transcription(self):
        for lang, suffix in (("ja", "レボリューションは"), ("zh", "纯粹的革命")):
            track = [[798, 935, p.HEARD["5323"][lang]]]
            caption = p.srt(track).decode("utf-8-sig")
            self.assertIn("00:00:26,600 --> 00:00:31,167", caption)
            self.assertIn(suffix, caption)

    def test_switch_and_rollback_preserve_both_inodes(self):
        with TemporaryDirectory() as d:
            oldpage, newpage, entry, unknown = (Path(d)/k for k in ("v581","v610","bookmark","other"))
            oldpage.write_bytes(b"old")
            newpage.write_bytes(b"new")
            entry.hardlink_to(oldpage)
            unknown.write_bytes(b"unrelated")
            p.switch(entry, oldpage, newpage)
            self.assertTrue(entry.samefile(newpage))
            self.assertEqual(oldpage.read_bytes(), b"old")
            with self.assertRaisesRegex(ValueError, "changed"):
                p.switch(unknown, newpage, oldpage)
            self.assertEqual(unknown.read_bytes(), b"unrelated")
            p.switch(entry, newpage, oldpage)
            self.assertTrue(entry.samefile(oldpage))
            self.assertEqual(newpage.read_bytes(), b"new")
