"""Are repeated base cycles also repeated audio? Compare actual masters and delivered AAC. No edit."""
import argparse
from pathlib import Path

import numpy as np

from . import audit_native416_paint_rocket_readback as replay
from .audit_final_media_history import check, sha

geo, fam, audit = replay.geo, replay.fam, replay.audit
mapping, audio, SPF = replay.mapping, audit.audio, replay.mapping.SPF
OUT = "native416_cycle_audio_v578_20261216"
V576 = "BB7B5380F28ED9EF1C8ABD571F69584C03F49F37E5FA1B73FC02A52DE4AF8AEB"


def differing(left, right):
    """Count stereo sample times, not scalar channel samples."""
    check(left.shape == right.shape and left.ndim == 2 and left.shape[1] == 2 and len(left)
          and np.isfinite(left).all() and np.isfinite(right).all(), "incompatible stereo")
    return int(np.count_nonzero(np.any(left != right, axis=1)))


def tail(data):
    check(data.ndim == 2 and data.shape[1] == 2 and len(data) and np.isfinite(data).all(), "invalid tail")
    at = np.flatnonzero(data.any(axis=1))
    stop = int(at[-1])+1 if len(at) else 0
    return dict(nonzero=len(at), last_exclusive=stop, silent_whole_frames=(len(data)-stop)//SPF,
                peak=float(np.abs(data).max()), sha256=sha(data))


def compare(group, window, frames, proposals, pcm, decoded, cues):
    event = window["event"]
    start, cut, end, size = (int(window[k]) for k in ("before", "stop", "end", "cycle"))
    check(size == 30 and size <= start < start+size <= cut < end <= len(frames)
          and len(pcm) == len(frames)*SPF <= len(decoded), "interval outside chapter")
    left = frames[start-size:start]
    right = proposals[:size]
    check(len(right) == size and len({z["picture_pair"] for z in left}) == size
          and all(t["event"] == event and int(t["frame"]) == pos
                  for pos, t in enumerate(frames[start-size:end], start-size)), "different base window")
    rows = []
    for pos, (a, b) in enumerate(zip(left, right, strict=True)):
        i, j = start-size+pos, start+pos
        check(b["event"] == event and int(b["previous"]) == j and b["within"] == "True"
              and a["picture_pair"] == b["phase_key"] and frames[j]["held"] == "True"
              and int(a["source_index"]) == int(b["source_index"]) == pos, "not a repeated source phase")
        row = dict(group=group, event=event, prior=i, repeat=j, left=a["identity"], right=b["source"],
                   ordinal=pos, base_sha256=a["picture_pair"], same_captions=a["text"] == frames[j]["text"])
        for name, stream in (("pcm", pcm), ("aac_decode", decoded)):
            x, y = stream[i*SPF:(i+1)*SPF], stream[j*SPF:(j+1)*SPF]
            delta = differing(x, y)
            if name == "pcm":
                check(sha(x) == a["stereo"] and sha(y) == frames[j]["stereo"], "wrong audio position")
            row.update({name+"_different": delta, name+"_left": sha(x), name+"_right": sha(y)})
        rows.append(row)
    sound = [q for q in cues if q["event"] == event]
    se, = [c for c in sound if c["bus"] == "SE"]
    check(se["start"] <= (start-size)*SPF and se["end"] >= (start+size)*SPF,
          "SE does not span both periods")
    entry = dict(group=group, event=event, start=start, prior=start-size, same_pictures=size,
                 same_text=sum(z["same_captions"] for z in rows),
                 different_pcm=sum(z["pcm_different"] for z in rows),
                 different_aac=sum(z["aac_decode_different"] for z in rows),
                 se_request=se["request"], se_source=se["sha256"], se_start=se["start"], se_end=se["end"],
                 overlap_voice=sum(max(0, min(end*SPF, c["end"])-max(cut*SPF, c["start"]))
                                   for c in sound if c["bus"] == "VOICE"),
                 cut=cut, end=end, automatic_trim=False)
    for name, stream in (("pcm", pcm), ("aac", decoded)):
        z = tail(stream[cut*SPF:end*SPF])
        entry.update({name+"_"+k: v for k, v in z.items()})
    return rows, entry


def build(root):
    pins = {}
    ready, = geo.readback(root, pins, audit.draft.hub.OUT, audit.draft.V483, ["FIRST_WATCH.csv"])
    delivered, = geo.readback(root, pins, replay.OUT, V576, ["FILES.csv"])
    windows, props, conflicts = geo.readback(root, pins, mapping.OUT, replay.V575,
                                            ["WINDOWS.csv", "FRAMES.csv", "CONFLICTS.csv"])
    frames, = geo.readback(root, pins, audit.OUT, mapping.tails.V488, ["FRAMES.csv"])
    pairs, results, media = [], [], []
    for g in (7, 8):
        item, = [z for z in ready if z["group"] == str(g)]
        report, doc = audio.prior_mix(item, pins)
        pcm, chapters, journal, _ = audio.reconstruct(g, doc["mix"], pins)
        files, decoded, _ = audio.verify_tracks(g, report, doc, item, pins, pcm)
        check({(x["edition"], x["sha256"], x["aac"]) for x in files} ==
              {(x["edition"], x["sha256"], x["aac"]) for x in delivered if x["group"] == str(g)},
              "other audio in review")
        for f in files:
            path = next(Path(z["delivery"]) for z in delivered if z["sha256"] == f["sha256"])
            check(path.samefile(f["path"]), "delivery no longer linked")
            media.append(dict(f, delivery=str(path), decoded=sha(decoded), pcm=sha(pcm)))
        group_frames = [z for z in frames if z["group"] == str(g)]
        for w in windows:
            if w["group"] != str(g):
                continue
            ch = chapters[w["event"]]
            check(ch["start_frame"] <= int(w["before"])-30 and ch["end_frame_exclusive"] == int(w["end"]),
                  "different event interval")
            rows, summary = compare(g, w, group_frames, [z for z in props if z["event"] == w["event"]],
                                    pcm, decoded, journal)
            pairs.extend(rows)
            results.append(summary)
    check(len(results) == 4 and len(pairs) == 120 and
          all(z["different_pcm"] == z["different_aac"] == 48000 for z in results), "changed pair contrast")
    rocket, = [z for z in results if z["group"] == 8]
    check(rocket["se_request"] == "2258" and rocket["cut"] == 435 and rocket["end"] == 488
          and rocket["pcm_last_exclusive"] == 57152 and rocket["aac_last_exclusive"] == 58688
          and rocket["pcm_silent_whole_frames"] == 17 and rocket["aac_silent_whole_frames"] == 16
          and all((z["left"], z["right"]) == ("patch:1526", "patch:1527") for z in pairs if z["group"] == 8)
          and [int(z["frame"]) for z in conflicts] == list(range(472, 488)), "rocket tail changed")
    result = dict(events=len(results), paired_frames=len(pairs), different_stereo_times=len(pairs)*SPF,
                  different_pcm_blocks=len(pairs), different_aac_blocks=len(pairs), reviewed=len(media),
                  render_allowed=False, human_approved=False, upload=False,
                  scope="Picture matches are for the scheduled base only. Sound differs on the existing clock. "
                        "A nonzero AAC tail is not proof of game timing or audibility. No removal or extension.")
    return fam.stages.policy.outputs(result, pins, FILES=media, PAIRS=pairs, INTERVALS=results)


def run(root, mode):
    docs = build(root)
    fam.cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
