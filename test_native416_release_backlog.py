from pathlib import Path
import unittest

from tools.frida_runtime_probe import audit_native416_release_backlog as a


class Backlog(unittest.TestCase):
    def setUp(self):
        self.scope = {k: dict(status="HOLD") for k in a.HOLD}
        self.scope.update({k: dict(status="QUARANTINED") for k in a.QUARANTINE})
        self.held = [dict(group=z[0], family=k, status="HOLD_REVIEW_AND_UPLOAD", edition=t)
                     for k, z in a.HOLD.items() for t in a.release.LANG]
        self.media = []
        j = 0
        for n in range(1, 41):
            skip = n in a.release.watch.HOLD
            langs = a.release.LANG if skip or j < 16 else ("none",)
            self.media.extend(dict(group=n, family=str(n), status="HOLD" if skip else "FIRST_WATCH",
                                   primary=not skip and k == langs[-1], edition=k,
                                   frames=3414+int(j < 26)) for k in langs)
            j += int(not skip)

    def test_no_status_changes(self):
        rows = a.reasons(self.scope, self.held)
        self.assertEqual(len(rows), 15)
        self.assertEqual({x["group"] for x in rows if x["status"] == "QUARANTINED"}, {""})
        self.assertTrue(all((Path(__file__).parent/x["evidence"]).is_file()
                            and x["next_action"] and not x["review"] and not x["publish"] for x in rows))

    def test_not_a_p_number(self):
        self.assertEqual(a.HOLD["ac0915"][0], 25)
        self.assertNotIn("ac6004", a.HOLD)
        self.assertIn("ac6004", a.QUARANTINE)

    def test_reject_release_by_metadata_change(self):
        self.scope["ac6005"]["status"] = "FIRST_WATCH"
        with self.assertRaises(ValueError):
            a.reasons(self.scope, self.held)

    def test_missing_edition(self):
        with self.assertRaises(ValueError):
            a.reasons(self.scope, self.held[1:])

    def test_count_once(self):
        counts = a.summarize(self.media)
        self.assertEqual((counts["watch_groups"], counts["watch_mp4"], counts["watch_frames"]), (30, 62, 102446))
        self.assertEqual((counts["hold_groups"], counts["hold_mp4"]), (10, 30))

    def test_mixed_editions(self):
        for z in [dict(frames=1), dict(primary=True), dict(status="FIRST_WATCH"), dict(edition="ja")]:
            with self.assertRaises(ValueError):
                a.summarize([dict(self.media[0], **z), *self.media[1:]])
