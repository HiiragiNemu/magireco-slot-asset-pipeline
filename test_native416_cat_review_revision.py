import unittest

from tools.frida_runtime_probe import build_native416_cat_review_revision as hub


class CatReview(unittest.TestCase):
    def setUp(self):
        digests = {l: l*3 for l in ("none", "ja", "zh")}
        self.proof = dict(family="ac1101", group=6, action="WITHDRAW_FIRST_WATCH", cross_chapter_frames=230,
                          human_approved=False, upload=False, prior_sha256=digests)
        self.items = [dict(group="6", family="ac1101", status="FIRST_WATCH", edition=k, path=k,
                           sha256=v, approved="False", upload="False") for k, v in digests.items()]
        self.watch = [dict(family="ac1101", group="6", sha256=digests["zh"]), dict(group="7")]
        self.families = [dict(family="ac1101", status="FIRST_WATCH", sha256=digests["zh"],
                              human_approved="False", publish="False")]
        self.issues = [dict(family="ac6004", status="QUARANTINED")]

    def call(self):
        return hub.withdraw(self.watch, [], self.families, self.issues, self.items, self.proof)

    def test_exactly_one_withdrawal_preserves_old_snapshot(self):
        first, held, families, blockers = self.call()
        self.assertEqual(first, [dict(group="7")])
        self.assertEqual(len(held), 3)
        self.assertEqual(families[0]["status"], "HOLD")
        self.assertEqual(self.families[0]["status"], "FIRST_WATCH")
        self.assertEqual([z["status"] for z in blockers], ["HOLD", "QUARANTINED"])
        self.assertEqual(blockers[-1]["family"], "ac6004")

    def test_do_not_relabel_changed_edition_or_approved_item(self):
        self.items[1]["sha256"] = "different"
        with self.assertRaisesRegex(ValueError, "disputed"):
            self.call()
        self.items[1]["sha256"] = self.proof["prior_sha256"]["ja"]
        self.items[0]["approved"] = "True"
        with self.assertRaisesRegex(ValueError, "disputed"):
            self.call()

    def test_no_withdrawal_without_all_three(self):
        self.items.pop()
        with self.assertRaisesRegex(ValueError, "disputed"):
            self.call()

    def test_no_unrelated_member_change(self):
        prior = [dict(group=str(i), sha256=str(i), path=str(i)) for i in range(97)]
        current = [dict(x, primary="False", status="HOLD") if x["group"] == "6" else x.copy() for x in prior]
        current[7]["path"] = "another file"
        with self.assertRaisesRegex(ValueError, "outside withdrawal"):
            hub.validate_media(current, prior, {})
