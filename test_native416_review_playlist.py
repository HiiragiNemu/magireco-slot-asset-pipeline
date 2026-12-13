from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.frida_runtime_probe import build_native416_review_playlist as audit


def entries(root):
    source, holds = [], []
    for n, name in enumerate(("ac7205", "ac1103", "ac1102", "ac0908", "ac1104", "ac7101"), 1):
        for lang in ("zh", "none"):
            file = str(root/f"{name} {lang}.mp4")
            row = dict(family=name, review_group_id=name, review_file=file, edition=lang,
                       sha256=name+lang, primary_review=str(lang == "zh"), automatic_qa="PASSED",
                       human_status="HUMAN_PLAYBACK_REQUIRED", publish_status="DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES",
                       audio_profile="no_bgm", frame_count=91, title="编号 "+name)
            source.append(row)
            if n in audit.PAUSED:
                holds.append(dict(group=str(n), family=name, review_group_id=name, path=file,
                                  sha256=name+lang, edition=lang, status="HOLD_REVIEW_AND_UPLOAD"))
    return source[::2], source, holds


class ManualListTests(unittest.TestCase):
    def test_preserves_original_numbers_and_unicode(self):
        q = audit.queue(*entries(Path.cwd()))
        self.assertEqual([x["group"] for x in q], [4, 6])
        lines = audit.playlist(q).decode("utf-8").splitlines()
        self.assertEqual(lines[0], "#EXTM3U")
        self.assertIn("04 编号 ac0908", lines[1])
        self.assertEqual(lines[2], q[0]["review_file"])
        self.assertEqual(len(lines), 5)

    def test_missing_nonprimary_hold_blocks_queue(self):
        p, r, h = entries(Path.cwd())
        with self.assertRaisesRegex(ValueError, "hold coverage"):
            audit.queue(p, r, h[:-1])

    def test_reject_music_duplicate_and_approval_changes(self):
        for k, v in (("audio_profile", "with_bgm"), ("sha256", "ac0908zh"),
                     ("human_status", "APPROVED"), ("family", "ac6004")):
            p, r, h = entries(Path.cwd())
            r[-1][k] = v
            with self.subTest(field=k), self.assertRaises(ValueError):
                audit.queue(p, r, h)

    def test_invalid_path_or_held_family_cannot_be_played(self):
        x = audit.queue(*entries(Path.cwd()))[0]
        for field, value in (("review_file", "not-absolute.mp4"), ("title", "bad\n#EXTINF"),
                             ("family", "ac1103"), ("group", 3), ("family", "ac6005")):
            with self.assertRaisesRegex(ValueError, "invalid playlist"):
                audit.playlist([{**x, field: value}])

    def test_copy_is_not_samefile(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source = root/"source"
            source.write_bytes(b"file")
            entry = root/"review.mp4"
            entry.write_bytes(source.read_bytes())
            row = dict(source_file=str(source), review_file=str(entry), link_mode="same_volume_hardlink",
                       sha256=audit.file_sha256(source))
            with self.assertRaisesRegex(ValueError, "copied"):
                audit.validate_links(root, [row], {})
