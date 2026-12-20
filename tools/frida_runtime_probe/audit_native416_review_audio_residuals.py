"""Audit 183 delivered voice placements against AAC, including uncovered samples, not merely file lengths."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_review_page_bindings as links
from . import audit_native416_vorbis_origin as ogg
from .audit_final_media_history import check, sha

geo, fam, stages, fifo = links.geo, links.fam, links.stages, links.fifo
recut = links.dwell.recut
OUT = "native416_review_audio_residuals_v548_20261216"
V547 = "DBE882D0FC1713CA2D39E884A1A960902F8342DC70E211209821930E8D2F3353"


def binding(root, pins, *names):
    return geo.readback(root, pins, links.OUT, V547, names)


def window_power(wave):
    """Count complete 10 ms source blocks (stereo RMS). No syllable or intelligibility claims."""
    check(wave.ndim == 2 and wave.shape[1] == 2 and np.isfinite(wave).all(), "invalid waveform")
    n = len(wave)//480
    grid = wave[:480*n].astype("f8").reshape(n, 960)
    power = np.mean(grid*grid, axis=1)
    high = np.flatnonzero(power >= 10**(-36/10))
    low = np.flatnonzero(power >= 10**(-48/10))
    return dict(blocks=n, active=len(low), first_active=int(low[0]) if len(low) else None,
                end_active=int(low[-1])+1 if len(low) else None, strong=len(high),
                end_strong=int(high[-1])+1 if len(high) else None, remainder=len(wave)%480,
                rms=links.dwell.prior.rms(wave) if len(wave) else 0)


def uncovered(pos, stop, pages):
    """The complement of this voice's caption intervals; never use the union of other speakers."""
    check(0 <= pos < stop and pages, "missing placement")
    cursor = pos
    for i, t in enumerate(pages):
        a, b = int(t["first"])*1600, int(t["end"])*1600
        check(cursor <= a < b and int(t["part"]) == i+1, "unordered pages")
        if cursor < min(a, stop):
            yield ("GAP" if i else "LEAD"), cursor, min(a, stop), int(t["page"])
        cursor = b
    if cursor < stop:
        yield "TAIL", cursor, stop, int(pages[-1]["page"])


def rebuild(row, roster, pins, pcm, bank):
    length = int(row["covered_frames"])*1600
    mix = np.zeros((length, 2), dtype="<f4")
    tracks = []
    for i, s in enumerate(roster, 1):
        p, n, h = int(s["sample"]), int(s["samples"]), s["sha256"]
        if h in bank:
            w = pcm(h)
        else:
            check(s["group"] == "39" and s["bus"] == "VOICE", "unindexed source")
            w = ogg.exact(Path(s["path"]), h, n)
            check(sha(w) == s["pcm_sha256"], "unbound story recording")
            pins[s["path"]] = h
        check(i == int(s["ordinal"]) and 0 <= p < p+n <= length and len(w) >= n, "mix order or length")
        if w[n:].any():
            check((s["group"], s["bus"], s["request"], len(w)-n) == ("7", "SE", "10404", 1)
                  and abs(w[-1]).max() < 1e-4, "nonzero trim")
        tracks.append((p, w[:n]))
        mix[p:p+n] += w[:n]
    mix *= float(row["gain"])
    check(len(tracks) == int(row["stems"]) and sha(mix) == row["pcm_sha256"], "could not reproduce mix")
    return tracks


def check_group(row, roster, lines, pages, tracks, decoded):
    found, intervals = [], []
    gain = float(row["gain"])
    for line in lines:
        idx = int(line["ordinal"])-1
        stem = roster[idx]
        pos, wave = tracks[idx]
        stop = pos+len(wave)
        check(stem["bus"] == "VOICE" and all(stem[f] == line[f] for f in
              ("group", "event", "request", "sha256", "sample", "samples", "ordinal")), "wrong speaker")
        labels = [z for z in pages if z["ordinal"] == line["ordinal"]]
        other = [t for i, t in enumerate(tracks) if i != idx and t[0] < stop and t[0]+len(t[1]) > pos]
        test = fifo.fit(decoded, pos, stop, (pos, wave), other, alternative=pos+1600)
        check(test["cosine"] > .96 and abs(test["gain"]-gain) < .01 and
              abs(test["alternative_gain"]) < .002, "full source not confirmed at programmed offset")
        key = dict(group=line["group"], ordinal=idx+1, event=line["event"], request=line["request"],
                   sha256=line["sha256"])
        found.append(dict(**key, sample=pos, stop=stop, pages=len(labels), first_page=labels[0]["page"],
                          last_page=labels[-1]["page"], end_margin=int(labels[-1]["end"])*1600-stop,
                          simultaneous_stems=len(other), **test))
        for kind, a, b, chapter_page in uncovered(pos, stop, labels):
            metric = window_power(wave[a-pos:b-pos])
            match = dict(cosine=None, gain=None, alternative_gain=None, negative_gain=None)
            if metric["active"]:
                # The +1f control can be identically silent inside a short lead or pause.
                # Test rival timing on every complete placement and its active tail only.
                match = fifo.fit(decoded, a, b, (pos, wave), other,
                                 alternative=pos+1600 if kind == "TAIL" else None)
            intervals.append(dict(**key, kind=kind, page=chapter_page, first_sample=a, stop_sample=b,
                                  **metric, **match))
    return found, intervals


def build(root):
    pins = {}
    groups, files, cues, voices, pages = binding(root, pins, "GROUPS.csv", "FILES.csv", "STEMS.csv",
                                                 "VOICES.csv", "PAGES.csv")
    pcm, bank, _ = fifo.sound_bank(root, pins)
    placements, windows, audits = [], [], []
    for row in groups:
        key = row["group"]
        records, lines, track = [[z for z in data if z["group"] == key] for data in (cues, voices, pages)]
        stems = rebuild(row, records, pins, pcm, bank)
        medium, = [f for f in files if f["group"] == key and f["edition"] == "none"]
        path = Path(medium["path"])
        geo.history.link(pins, path, medium["sha256"])
        check(recut.dual.cap.stream_sha(path, "a:0") == medium["aac"], "changed audio")
        audio = recut.dual.fx.audio(path)
        check(0 <= len(audio)-int(row["frames"])*1600 < 1024, "unexpected padding")
        found, intervals = check_group(row, records, lines, track, stems, audio)
        placements.extend(found)
        windows.extend(intervals)
        tails = [z for z in intervals if z["kind"] == "TAIL" and z["active"]]
        audits.append(dict(group=key, voices=len(found), stems=len(stems), pcm=row["pcm_sha256"],
                           frames=int(row["covered_frames"]), aac=medium["aac"],
                           minimum_fit=min(z["cosine"] for z in found),
                           active_tails=len(tails), strong_tails=sum(bool(z["strong"]) for z in tails)))
        del audio, stems
    active = [z for z in windows if z["active"]]
    tails = [z for z in active if z["kind"] == "TAIL"]
    check(len(placements) == 183 and sum(z["stems"] for z in audits) == 400
          and len(tails) == 24 and all(z["gain"] > .25 and abs(z["alternative_gain"]) < .01 for z in tails),
          "unexpected placement result")
    summary = dict(groups=len(groups), placements=len(placements), windows=len(windows),
                   by_kind=dict(Counter(z["kind"] for z in windows)),
                   active=dict(Counter(z["kind"] for z in active)),
                   stronger=dict(Counter(z["kind"] for z in active if z["strong"])),
                   min_cosine=min(z["cosine"] for z in placements),
                   distinct_active_tails=len({z["sha256"] for z in tails}),
                   minimum_guide_margin=min(z["end_margin"] for z in placements if z["group"] == "41"),
                   render_allowed=False, human_approved=False, upload=False,
                   scope="All v547 placements. Group 38 intro only. Source energy is not a missing word. "
                         "Residuals after accounting for overlapping stems, against AAC of the NONE release. "
                         "No actual game or human approval inferred.")
    return stages.policy.outputs(summary, pins, GROUPS=audits, FIT=placements, WINDOWS=windows)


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
