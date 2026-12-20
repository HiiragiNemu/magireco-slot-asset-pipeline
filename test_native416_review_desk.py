import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.frida_runtime_probe import audit_native416_review_desk as desk


class ReviewDeskTest(unittest.TestCase):
    def test_text_must_not_terminate_data(self):
        raw = [{"text": "</script>\n<&\"字幕"}]
        content = desk.data_html("@@PLAYBACK_INDEX@@", raw)
        self.assertNotIn(b"<", content)
        self.assertEqual(raw, json.loads(content))
        with self.assertRaises(ValueError):
            desk.data_html("empty", raw)

    def test_local_files_only(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root/"hub"/"flat"
            folder.mkdir(parents=True)
            file = folder/"#1% 试.mp4"
            file.touch()
            self.assertEqual("../hub/flat/%231%25%20%E8%AF%95.mp4", desk.media_link(root, folder, file))
            other = root/"held.mp4"
            other.touch()
            for bad in (other, folder/".."/".."/"held.mp4", folder):
                with self.assertRaises(ValueError):
                    desk.media_link(root, folder, bad)

    def test_no_external_content(self):
        template = desk.TEMPLATE.read_text("utf-8")
        self.assertIn("connect-src 'none'", template)
        self.assertEqual(1, template.count("@@PLAYBACK_INDEX@@"))
        self.assertNotIn("innerHTML", template)
        self.assertNotIn("https:", template)
        self.assertNotIn("http:", template)


if __name__ == "__main__":
    unittest.main()
