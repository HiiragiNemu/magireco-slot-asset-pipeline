import unittest

from tools.frida_runtime_probe import audit_native416_review_dialogue_trial as aud


def sample(**edits):
    return dict(dict(kind="TAIL", first_sample="16000", stop_sample="32000", strong="5", end_strong="6",
                     first_active="0", end_active="20", active="18", blocks="33", cosine=".98"), **edits)


class DialogueTrial(unittest.TestCase):
    def test_tail_last_block_not_full_silence(self):
        self.assertEqual(aud.propose(sample(), 10, 25, False), (16, "TAIL_TO_ACTIVITY"))
        self.assertEqual(aud.propose(sample(end_active="21"), 10, 25, False)[0], 17)

    def test_speaker_and_chapter_fences(self):
        self.assertEqual(aud.propose(sample(), 10, 13, False), (13, "TAIL_TO_LIMIT"))
        self.assertEqual(aud.propose(sample(), 10, 11, False), (10, "STRONG_AT_BOUNDARY"))
        with self.assertRaises(ValueError):
            aud.propose(sample(), 9, 20, False)

    def test_gaps_and_pauses(self):
        self.assertEqual(aud.propose(sample(kind="GAP"), 10, 20, False), (20, "BRIDGE_SAME_TAKE"))
        for changes in (dict(active="15"), dict(first_active="8"), dict(cosine=".82")):
            self.assertEqual(aud.propose(sample(kind="GAP", **changes), 10, 20, True)[0], 10)
        with self.assertRaises(ValueError):
            aud.propose(sample(kind="GAP"), 10, 21, False)

    def test_do_not_move_onsets_or_weak_tails(self):
        for changes in (dict(kind="LEAD"), dict(strong="4"), dict(cosine=".564342")):
            self.assertEqual(aud.propose(sample(**changes), 10, 20, False)[0], 10)

    def test_repeated_takes_must_be_independent(self):
        w = [sample(group="37", ordinal=str(i), sha256="x", request="2845", rms=".022",
                    gain=".28", cosine=".71", alternative_gain=".002") for i in range(6)]
        self.assertEqual(len(aud.replicated(w)), 6)
        self.assertEqual(aud.propose(w[0], 10, 20, True)[0], 16)
        with self.assertRaises(ValueError):
            aud.replicated(w[1:]+w[1:2])
        w[0]["sha256"] = "y"
        with self.assertRaises(ValueError):
            aud.replicated(w)

    def test_duplicate_words_keep_slots_and_bound_text(self):
        track = [dict(group="37", edition="zh", first=str(k*90), end=str(k*90+11),
                      page=str(k+1), lost="0", text="测试") for k in range(2)]
        proof = [dict(z, zh_sha256=aud.sha(z["text"].encode())) for z in track]
        candidates, intervals = aud.track_for(track, proof, "zh", 150, {("37", 1): 90})
        self.assertEqual(intervals, [(0, 90), (90, 101)])
        self.assertEqual(len(candidates), 2)
        with self.assertRaises(ValueError):
            aud.track_for(track, proof, "zh", 150, {("37", 1): 91})
        track[0]["text"] = "错"
        with self.assertRaises(ValueError):
            aud.track_for(track, proof, "zh", 150, {})


if __name__ == "__main__":
    unittest.main()
