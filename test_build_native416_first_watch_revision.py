import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools.frida_runtime_probe import build_native416_first_watch_revision as revision


class FirstWatchTests(unittest.TestCase):
    @staticmethod
    def queue():
        return [dict(group=i, family=f"ac{8100+i}", title=f"场景{i}", edition="none", automatic_qa="PASSED",
                     publish_status="DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES", human_status="HUMAN_PLAYBACK_REQUIRED",
                     review_file=str(Path.cwd()/f"{i}.mp4"), sha256=f"{i:064X}", audio_profile="no_bgm",
                     frame_count=74416-24 if i == 4 else 1)
                for i in range(1, 36) if i not in revision.HOLD]

    def test_atomic_write_no_replacement(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"review.m3u8"
            revision.publish(path, b"v1")
            revision.publish(path, b"v1")
            with self.assertRaises(ValueError):
                revision.publish(path, b"v2")
            self.assertEqual(list(Path(tmp).iterdir()), [path])
            self.assertEqual(path.read_bytes(), b"v1")

    def test_same_count_is_not_sufficient(self):
        rows = self.queue()
        for change in (dict(group=27), dict(sha256=rows[1]["sha256"]), dict(family=rows[1]["family"]),
                       dict(review_file=rows[1]["review_file"]), dict(frame_count=2)):
            with self.assertRaises(ValueError):
                revision.validate([dict(rows[0], **change), *rows[1:]], set())

    def test_held_sha_and_old_versions_fail(self):
        rows = self.queue()
        with self.assertRaises(ValueError):
            revision.validate(rows, {rows[0]["sha256"]})
        with patch.object(revision.gate, "history_hold", return_value="withdrawn"):
            with self.assertRaises(ValueError):
                revision.validate(rows, set())

    @patch.object(revision.gate, "history_hold", return_value=None)
    def test_queue_is_not_upload_or_approval(self, _):
        rows = self.queue()
        self.assertEqual(revision.validate(rows, set()).decode().count("#EXTINF:"), 25)
        for change in (dict(family="ac6004"), dict(human_status="APPROVED"), dict(audio_profile="with_bgm"),
                       dict(publish_status="READY"), dict(edition="ja"), dict(title="bad\n#EXTINF")):
            with self.assertRaises(ValueError):
                revision.validate([dict(rows[0], **change), *rows[1:]], set())

    def test_exact_extension_scope(self):
        q = dict(self.queue()[0], family="ac4003", frame_count="1300", group=18)
        good = revision.replace(q, 18, Path("new"), "different", 1301, ("evidence", "sha"), "probe")
        self.assertEqual(good["frame_count"], "1301")
        self.assertEqual(good["link_mode"], "index_only")
        self.assertEqual(q["frame_count"], "1300")
        for bad in (dict(family="ac7002"), dict(edition="zh"), dict(frame_count=1301), dict(sha256="different")):
            with self.assertRaises(ValueError):
                revision.replace(dict(q, **bad), 18, Path("new"), "different", 1301, ("x", "y"), "probe")


if __name__ == "__main__":
    unittest.main()
