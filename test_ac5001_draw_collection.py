import unittest
from pathlib import Path

import numpy as np

from tools.frida_runtime_probe import build_ac5001_draw_collection as film
from tools.frida_runtime_probe import build_native416_draw_delivery as release


def projection():
    data = np.tile(np.r_[np.arange(film.A), np.arange(211, 310)], (36, 1))
    pos = film.A
    rows = []
    for row, (start, length) in enumerate([(95, 26)]+[(95, 22)]*4+[(108, 26), (108, 13)]+
                                         [(108, 9)]*4+[(108, 22), (108, 13)]+[(108, 9)]*4+[(71, 18)], 1):
        data[row, start:start+length] = np.arange(pos, pos+length)
        rows.append(dict(first=start, end=start+length, row=row, offset=pos))
        pos += length
    return rows, data


class DrawTests(unittest.TestCase):
    def test_no_repeat_of_common_call_and_no_orphan_timed_image(self):
        rows, idx = projection()
        segments, loc, order = film.timeline(rows, idx)
        self.assertEqual([x["row"] for x in segments], [18, *range(1, 18)])
        self.assertEqual(set(order), set(range(film.A, film.codec.N)))
        self.assertEqual((len(order), segments[-1]["end_frame_exclusive"]), (726, film.N))
        self.assertEqual(set(loc[:film.A]), set(range(film.A)))
        for seg in segments:
            n = seg["end_frame_exclusive"]-seg["start_frame"]
            self.assertGreaterEqual(n, 36)
            self.assertEqual(n, (seg["clock_end"]-seg["clock_first"])*seg["hold"])
        for donor in idx:
            first = loc[donor]
            self.assertFalse(np.any((first >= film.A) & (first < film.B)))
            np.testing.assert_equal(first[331:], first[211:310])
        self.assertIn("85,88,q=1", film.protect(dict(idx=idx, order=order), False))
        self.assertIn("q=1", film.protect(dict(idx=idx, order=order), True))

    def test_do_not_borrow_unrelated_or_repeated_ranges(self):
        rows, idx = projection()
        for field in ("offset", "first", "end", "row"):
            wrong = [dict(x) for x in rows]
            wrong[3][field] += 1
            with self.assertRaises(ValueError):
                film.timeline(wrong, idx)
        with self.assertRaisesRegex(ValueError, "18 differences"):
            film.timeline(rows[:-1], idx)

    def test_join_preserves_b_frames_and_packet_payload(self):
        prior = [dict(pts=512*i, dts=512*(k-2), duration=512, data_hash=str(i),
                      flags="K__" if not k else "___") for k, i in enumerate([0, 3, 1, 2])]
        new = film.rebase(prior, ("pts", "dts"), film.A*512)
        self.assertEqual(len(film.identical_packets(prior, new, film.A)), 64)
        for change in [dict(pts=100), dict(dts=0), dict(duration=511), dict(data_hash="altered"), dict(flags="K__")]:
            with self.assertRaisesRegex(ValueError, "altered"):
                film.identical_packets(prior, new[:-1]+[dict(new[-1], **change)], film.A)
        with self.assertRaisesRegex(ValueError, "boundary"):
            film.identical_packets(prior, new[:-1], film.A)

    def test_rebase_only_source_positions_and_never_fill_empty_selector(self):
        body = [dict(title=str(i), start_frame=i*1000,
                     end_frame_exclusive=(i+1)*1000 if i < 9 else film.draw.N) for i in range(10)]
        routes = [dict(row=i, chapter=1, entry="enter", entry_frame="0", transformation="",
                       transformation_frame="", result="end", result_frame="10") for i in range(45)]
        chapters, corrected = film.chapters(body, routes)
        self.assertEqual(len(chapters), 12)
        self.assertEqual((chapters[1]["start_frame"], chapters[-1]["start_frame"]), (331, 14818))
        self.assertEqual((corrected[0]["entry_frame"], corrected[0]["transformation_frame"]), (331, ""))
        self.assertEqual(routes[0]["entry_frame"], "0")
        for change in (dict(result_frame=1000), dict(chapter=0), dict(transformation_frame=10)):
            with self.assertRaises(ValueError):
                film.chapters(body, [dict(routes[0], **change)]+routes[1:])

    def test_revise_38_not_41_and_do_not_imply_approval(self):
        old = dict(group="38", edition="none", title="old", family="ac5101", sha256=film.OLD,
                   frame_count=film.draw.N, human_status=film.guide.HUMAN, publish_status=film.guide.STOP,
                   review_file="old.mp4", link_mode="index_only")
        unchanged = dict(group="41", sha256="prior")
        scope = [dict(family=f, status=status, publish="False", human_approved="False", sha256=h, path=path)
                 for f, status, h, path in [("ac5001", "CLASSIFICATION_PENDING", "", ""),
                                           ("ac5101", "FIRST_WATCH_CARD_COMPOSITE_REVIEW", film.OLD, "old.mp4")]]
        next_film = dict(edition="zh", path="new.mp4", sha256="abc", frame_rate="30/1", frame_count=film.N)
        def revise(items, state, item=next_film):
            return release.replace(items, state, [], [], item, Path("proof"), "verified")
        new, families, revisions, bridge = revise([old, unchanged], scope)
        self.assertEqual(revisions[0]["frame_delta"], 1057)
        self.assertEqual(new[1], unchanged)
        self.assertEqual({q["path"] for q in bridge+families}, {"new.mp4"})
        self.assertEqual(new[0]["edition"], "zh")
        self.assertEqual(old["edition"], "none")
        self.assertEqual(old["frame_count"], film.draw.N)
        for bad in [dict(old, human_status="APPROVED"), dict(old, sha256="legacy"), dict(old, family="ac6004")]:
            with self.assertRaises(ValueError):
                revise([bad], scope)
        with self.assertRaises(ValueError):
            revise([old], [dict(scope[0], status="QUARANTINED"), scope[1]])

    def test_old_and_new_admission_policies_are_distinct(self):
        report = dict(title=film.TITLE, source_body=film.OLD, strict_no_bgm=True, automatic_qa="PASSED",
                      families=list(release.FAMILIES), runtime_exact=False, human_approved=False,
                      publishable=False, exhaustive=False, intro=331, body=14487, appendix=726, frames=film.N,
                      chapters=[dict(start_frame=x) for x in (0, 331, *range(1000, 10000, 1000), 14818)],
                      media=[], checks={}, mix=dict(voice=1, se=56, bgm=0))
        for k in film.FILES:
            report["media"].append(dict(edition=k, sha256=k, human_status=film.guide.HUMAN, frame_count=film.N,
                                        automatic_qa="PASSED", audio_profile="no_bgm", publish_status=film.guide.STOP))
            report["checks"][k] = dict(aac="mix", access_units="intact", pts=dict(pts_sha256="same", exact=True),
                sound=dict(onsets=[dict(lag_samples=0)]*2, body=dict(similarity=dict.fromkeys(range(45), 1)),
                           comparison_silence_peak=0),
                picture=dict(captions=None if k == "none" else dict(visible=33, weak=[]),
                             contrast=[dict(comparisons=1681, min=.5, max=1.5)]*4))
        self.assertEqual(len(release.check_report(report)), 3)
        for change in [dict(publishable=True), dict(human_approved=True), dict(exhaustive=True),
                       dict(source_body="unidentified"), dict(appendix=278), dict(strict_no_bgm=False)]:
            with self.assertRaises(ValueError):
                release.check_report(dict(report, **change))
        report["checks"]["zh"]["sound"]["onsets"][0]["lag_samples"] = 1
        with self.assertRaisesRegex(ValueError, "sound"):
            release.check_report(report)
