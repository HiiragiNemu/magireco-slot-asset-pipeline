"""Remove only identical, silent, caption-free trailing holds from an in-memory clock test."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_paint_rocket_repeats as audit
from .audit_final_media_history import check, sha

fam, geo, prev, audio = audit.fam, audit.geo, audit.prev, audit.audio
OUT = "native416_paint_rocket_tails_v490_20261216"
V488 = "A15F998B74A55918D5BD1031DFD6BA34E9958A640B1A57EE73E939152EE81531"
SPF = audit.SPF
EMPTY = sha(repr(()).encode())
SILENCE = sha(np.zeros((SPF, 2), "<f4"))


def key(x):
    return x["picture_pair"], x["stereo"], x["text"]


def trim(ticks):
    """The first silent hold is retained; no matching across a cut or into an authored still."""
    check(ticks and len({z["event"] for z in ticks}) == 1, "mixed event")
    i = len(ticks)
    for x in reversed(ticks):
        if (x["held"] != "True" or x["silent"] != "True" or x["text"] != EMPTY or x["stereo"] != SILENCE
                or key(x) != key(ticks[-1])):
            break
        i -= 1
    return min(i+1, len(ticks))


def audio_row(cue, row, stop, pins):
    """Check individual stems; a silent sum alone can hide cancellation."""
    path = Path(cue["source"])
    wave = prev.ogg.exact(path, cue["sha256"], cue["granule"])
    pins[str(path)] = cue["sha256"]
    first = int(cue["start_sample"])
    length = min(len(wave), stop*SPF-first)
    check(length > 0 and sha(wave[:cue["samples"]]) == row["pcm_sha256"], "cue identity")
    excluded = wave[length:]
    legacy = len(wave)-cue["samples"]
    if excluded.any():
        check(cue["unit"] == "ac7206_001" and cue["request"] == "10404" and
              len(excluded) == legacy == 1 and float(np.abs(excluded).max()) < 1e-5,
              "nonzero discarded signal")
    check(length <= cue["samples"] and (length == cue["samples"] or cue["bus"] == "SE"),
          "unexpected new cut")
    return dict(group=row["group"], event=row["event"], request=cue["request"], bus=cue["bus"], local=first,
                old_samples=cue["samples"], samples=length, legacy_omitted=legacy, trimmed=cue["samples"]-length,
                new_omitted_peak=float(np.abs(wave[length:cue["samples"]]).max(initial=0)),
                full_omitted_peak=float(np.abs(excluded).max(initial=0)), pcm_sha256=sha(wave[:length]))


def bind_routes(routes, chapters):
    result = []
    for z in routes:
        seq = [chapters[k] for k in z["path"].split(">") if k in chapters]
        a = [s["first"] for s in seq]
        b = [s["out"] for s in seq]
        check(a == [int(x) for x in z["first"].split("|") if x] and b == sorted(set(b)) and
              (bool(z["deferred"]) or seq), "order changed")
        result.append(dict(z, revised="|".join(map(str, b))))
    return result


def build(root):
    pins = {}
    ready, = geo.readback(root, pins, audit.draft.hub.OUT, audit.draft.V483, ["FIRST_WATCH.csv"])
    ticks, paths = geo.readback(root, pins, audit.OUT, V488, ["FRAMES.csv", "ROUTES.csv"])
    pages, = geo.readback(root, pins, prev.pg.OUT, prev.burns.V480, ["PAGES.csv"])
    result, edits, removed, cues, subt, overlaps, cuts = [], {}, [], [], [], [], []
    for group in (7, 8):
        item, = [z for z in ready if z["group"] == str(group)]
        report, doc = audio.prior_mix(item, pins)
        mix = doc["mix"]
        pcm, chs, journal, _ = audio.reconstruct(group, mix, pins)
        scoped = [z for z in ticks if z["group"] == str(group)]
        check([int(z["frame"]) for z in scoped] == list(range(len(pcm)//SPF)), "frame sequence")
        retained, chunks = [], []
        for e, ch in chs.items():
            first, end = ch["start_frame"], ch["end_frame_exclusive"]
            section = scoped[first:end]
            n = trim(section)
            check(section[0]["event"] == e and not pcm[(first+n)*SPF:end*SPF].any(), "audio changed")
            start = len(retained)
            if chunks:
                before = chunks[-1]
                cuts.append(dict(group=group, event=e, out=start,
                                 jump=float(abs(before[-1]-pcm[first*SPF]).max()),
                                 prior_jump=float(abs(pcm[first*SPF-1]-pcm[first*SPF]).max())))
            retained.extend(section[:n])
            chunks.append(pcm[first*SPF:(first+n)*SPF])
            edits[e] = dict(group=group, event=e, first=first, end=end, out=start,
                            out_end=start+n, removed=end-first-n)
            for x in section[n:]:
                check(key(x) == key(section[n-1]), "non-identical tail")
                removed.append(dict(group=group, event=e, old=x["frame"], retained_source=first+n-1,
                                    retained_out=start+n-1, silent=True, text=False, only_edited_hold=True))
        track = np.concatenate(chunks)
        for t, block in zip(retained, track.reshape(-1, SPF, 2), strict=True):
            check(sha(block) == t["stereo"], "sample drift")
        for c, row in zip(mix["cues"], journal, strict=True):
            part = edits[c["unit"]]
            ref = audio_row(c, row, part["out_end"]-part["out"], pins)
            new_start = part["out"]*SPF+ref["local"]
            cues.append(dict(ref, new_start=new_start, new_end=new_start+ref["samples"]))
        for z in report["captions"]["page_windows"]:
            part = edits[z["event"]]
            delta = part["out"]-part["first"]
            for lang in prev.pg.LANG:
                src, = [p for p in pages if p["group"] == str(group) and p["edition"] == lang
                        and int(p["page"]) == z["page"]]
                a, b = int(src["first"])+delta, int(src["end"])+delta
                check(part["out"] <= a < b <= part["out_end"], "caption clipped")
                subt.append(dict(group=group, edition=lang, event=z["event"], page=z["page"],
                                  first=a, end=b, text=src["text"]))
        sequence = list(map(key, retained))
        check(set(sequence) == set(map(key, scoped)), "lost visual, audio or text combination")
        runs = audit.ranges(sequence, [z["event"] for z in retained])
        spans = [z for z in runs if z["across"] and z["length"] >= 2]
        overlaps.extend(dict(group=group, **z) for z in spans)
        result.append(dict(group=group, prior=len(scoped), after=len(retained), reduced=len(scoped)-len(retained),
                           unique=len(set(sequence)), remaining=len(retained)-len(set(sequence)),
                           max_cross=spans[0]["length"], max_self=max((z["length"] for z in runs
                           if not z["across"]), default=0), pcm_sha256=sha(track)))
    trace = bind_routes(paths, edits)
    check(len(cues) == 38 and len(subt) == 36 and len(edits) == 19 and len(trace) == 45 and
          Counter(z["event"] for z in removed) == dict(ac7206_006=12, ac7206_009=16, ac7206_010=16,
          ac7206_011=16, ac7206_012=12, ac7210_002=16) and all(z["jump"] == z["prior_jump"] for z in cuts)
          and [(z["after"], z["max_cross"], z["max_self"]) for z in result] == [(1548, 12, 0), (1338, 10, 0)]
          and not any(z["new_omitted_peak"] for z in cues), "different output scope")
    summary = dict(groups=result, removed=len(removed), remaining=sum(z["remaining"] for z in result),
                   affected_stems=sum(bool(z["trimmed"]) for z in cues),
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Internal only. New cuts remove zeroes; prior one-sample 10404 omission remains documented. "
                         "Do not split other repeated audio or substitute missing branches.")
    return fam.stages.policy.outputs(summary, pins, GROUPS=result, CHAPTERS=list(edits.values()), OMITTED=removed,
        CALLS=cues, PAGES=subt, ROUTES=trace, JOINS=cuts, SHARED=overlaps)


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
