import unittest

from tools.frida_runtime_probe import build_native416_authoritative_longform_review_hub as hub
from tools.frida_runtime_probe import repair_ac1102_voice_captions as ranch


def fixtures():
    draft = ranch.bound(ranch.SUPPLEMENT, ranch.TEXT_SHA)
    starts = list(ranch.TRIM_ENDS) + [27000+i*1500 for i in range(23)] + [127200]
    rows = [dict(start_ms=x, end_ms=ranch.TRIM_ENDS.get(x, x+850)+100, text=f"original {x}")
            for x in sorted(starts)]
    windows = {key: dict(end_ms=end) for key, end in zip(ranch.ONSET, (91090, 112310, 114641, 128541))}
    return rows, draft, windows


class RanchCaptions(unittest.TestCase):
    def test_supplement_pairs_and_trims_without_retiming_existing_starts(self):
        rows, draft, windows = fixtures()
        out = [ranch.revise(rows, k, draft, windows) for k in ranch.LANGS]
        self.assertEqual([[r["start_ms"], r["end_ms"]] for r in out[0]],
                         [[r["start_ms"], r["end_ms"]] for r in out[1]])
        for cues in out:
            self.assertEqual(36, len(cues))
            self.assertEqual(rows[-1], cues[-1])
            self.assertEqual(cues[-2]["end_ms"], 127200)
            self.assertTrue(all(a["end_ms"] <= b["start_ms"] for a, b in zip(cues, cues[1:])))
            self.assertTrue({(r["text"], r["start_ms"]) for r in rows}.issubset(
                {(r["text"], r["start_ms"]) for r in cues}))
            self.assertEqual([118800, 121100, 123700, 124967], [r["start_ms"] for r in cues[-5:-1]])
            self.assertEqual(111500, next(r["end_ms"] for r in cues if r["start_ms"] == 110200))
        self.assertNotEqual(out[0][-2]["text"], out[1][-2]["text"])

    def test_missing_duplicate_untranslated_or_mistimed_page(self):
        for field, value in (("ja", ""), ("ja", "a\nb\nc"), ("offset_ms", 50), ("request", "4043")):
            rows, draft, windows = fixtures()
            draft["pages"][0][field] = value
            with self.assertRaises(ValueError):
                ranch.revise(rows, "ja", draft, windows)
        rows, draft, windows = fixtures()
        draft["pages"].pop()
        with self.assertRaises(ValueError):
            ranch.revise(rows, "zh", draft, windows)

    def test_fade_cannot_swallow_following_cue_or_extend_short_recording(self):
        rows, draft, windows = fixtures()
        windows["4046"]["end_ms"] = 123800
        with self.assertRaises(ValueError):
            ranch.revise(rows, "ja", draft, windows)
        rows, draft, windows = fixtures()
        rows[-1]["start_ms"] += 1
        with self.assertRaises(ValueError):
            ranch.revise(rows, "ja", draft, windows)

    def test_revision_scope_and_none_identity(self):
        base = hub.read_plan(ranch.BASE)
        new = hub.read_plan(ranch.BASE.with_name(ranch.BASE.name.replace("v17", "v18")))
        changed = [(a, b) for a, b in zip(base["groups"], new["groups"], strict=True) if a != b]
        (a, b), = changed
        self.assertEqual((a["family"], b["family"]), ("ac1102", "ac1102"))
        self.assertEqual(b["review_group_id"], ranch.GROUP)
        self.assertEqual(b["evidence"]["kind"], "ranch_voice_captions")
        self.assertEqual([(m["path"], m["sha256"]) for m in a["media"] if m["edition"] == "none"],
                         [(m["path"], m["sha256"]) for m in b["media"] if m["edition"] == "none"])
        self.assertEqual(["ja", "zh"], [v["edition"] for u, v in zip(a["media"], b["media"], strict=True)
                                        if u["sha256"] != v["sha256"]])

    def test_old_mix_stays_readable_but_is_not_publishable(self):
        plan = dict(release_id="authority_v17_34families_20261212",
                    groups=[dict(family="ac1102", evidence=dict(kind="production_verification_media"))])
        with self.assertRaisesRegex(hub.ReviewHubError, "four voice requests"):
            hub._check_bus_screen(plan, "")

    def test_no_draft_promotion(self):
        rows, draft, windows = fixtures()
        draft["status"] = "APPROVED"
        with self.assertRaises(ValueError):
            ranch.revise(rows, "zh", draft, windows)
