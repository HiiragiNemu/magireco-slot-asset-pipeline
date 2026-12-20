"""Prepare reversible external caption clocks for two existing NONE longforms, without replacing releases."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_review_voice_dwell as dwell
from .audit_final_media_history import check, sha

geo, fam, stages, fifo = dwell.geo, dwell.fam, dwell.stages, dwell.fifo
pg = dwell.burns.pg
V545 = "88262BFFAFE4D923233605F2EBDB5933141F137E4BFF9538BA733283BF7932DD"
OUT = "native416_review_voice_sidecars_v546_20261216"
UPDATES = {"4": {"3512": (1860, 1911)}, "22": {"8033": (818, 865), "8038": (3237, 3326),
                                               "8454": (3372, 3533), "9963": (3708, 3875)}}


def boundaries(row, previous, following):
    a, b = int(row["frame"]), int(row["end"])
    check(a <= int(row["first"]) <= a+1 and a >= previous and int(row["sample"])//1600 == a,
          "onset outside window")
    if int(row["strong_blocks"]):
        check(int(row["past_end"]) > 0 and float(row["tail_cosine"]) > .89, "unconfirmed tail")
        b = max(b, (int(row["sample"])+int(row["audio_samples"])+1599)//1600)
    check(a < b <= min(following, int(row["chapter_end"])), "extension intersects another cue or chapter")
    return a, b


def ms(f):
    # The largest whole ms that is still on this frame even for the older float PTS evaluation.
    m = f*1000//30
    if pg.visible(m, True) > f:
        m -= 1
    check(m >= 0 and pg.visible(m, True) == pg.visible(m, False) == f, "unrepresentable caption frame")
    return m


def propose(group, pages, voices, n):
    proposed, intervals, changed = [], [], {}
    prior_end = 0
    for i, (z, q) in enumerate(zip(pages, voices, strict=True)):
        check(group == z["group"] == q["group"] and int(z["page"]) == int(q["page"]) == i+1
              and (z["first"], z["end"]) == (q["first"], q["end"]) and not int(z["lost"])
              and z["text"].strip() == z["text"] and z["text"], "wrong original page")
        next_frame = int(voices[i+1]["frame"]) if i+1 < len(voices) else n
        a, b = boundaries(q, prior_end, next_frame)
        if (a, b) != (int(z["first"]), int(z["end"])):
            changed[q["request"]] = (a, b)
        proposed.append(dict(start_ms=ms(a), end_ms=ms(b), text=z["text"]))
        prior_end = b
        intervals.append((a, b))
    check(changed == UPDATES[group] and len(voices) == 12, "wrong correction scope")
    return proposed, intervals


def test_srt(tmp, candidate, intervals, n, style, fonts):
    # No MP4 is written or passed through a filter. Probe on an anonymous flat background.
    src = tmp/"probe.srt"
    pg.sr.write_srt(src, candidate)
    check(pg.sr.parse_srt(src) == candidate, "text round trip")
    spec = pg.filter_spec(style, 15, fonts["noto"], 0)
    filt = spec+",extractplanes=y,crop=416:80:0:152"
    args = [*dwell.burns.FF, "-f", "lavfi", "-i", "color=color=gray:s=416x232:r=30",
            "-frames:v", str(n), "-vf", filt, "-fps_mode", "passthrough", "-pix_fmt", "gray", "-f",
            "rawvideo", "-"]
    masks = set()
    with dwell.burns.pipe(subprocess.Popen(args, cwd=tmp, stdout=subprocess.PIPE,
                                           stdin=subprocess.DEVNULL)) as stream:
        page = 0
        for i in range(0, n, 80):
            chunk = dwell.burns.read(stream, min(80, n-i), 1)[:, 0]
            for f, frame in enumerate(chunk, i):
                while page < len(intervals) and f >= intervals[page][1]:
                    page += 1
                expected = page < len(intervals) and f >= intervals[page][0]
                present = int(frame.max())-int(frame.min()) > 60
                check(expected == present, f"external subtitle occupancy at {f}")
                if present and f == intervals[page][0]:
                    masks.add(sha(frame))
    check(len(masks) == len(candidate), "repeated or blank subtitle image")
    return src.read_bytes()


def build(root):
    pins = {}
    files, rows = geo.readback(root, pins, dwell.OUT, V545, ["FILES.csv", "VOICES.csv"])
    source, = geo.readback(root, pins, pg.OUT, dwell.burns.V480, ["PAGES.csv"])
    watch, = geo.readback(root, pins, fifo.locks.WATCH, fifo.locks.V483, ["SUMMARY.json"])
    folder = Path(watch["delivery"])
    name = "02_全部64个版本.csv"
    manifest = geo.pinned(pins, folder/name, watch["index_sha256"][name])
    style, fonts = pg.resources(root, pins)
    docs, changes, bindings = {}, [], []
    for group, (family, _, _) in dwell.CASES.items():
        video, = [v for v in files if v["group"] == group and v["edition"] == "none"]
        link, = [z for z in manifest if int(z["组号"]) == int(group) and z["版本"] == "NONE"]
        path = Path(link["交付路径"])
        n = int(video["frames"])
        check(path.is_relative_to(folder) and path.samefile(video["path"]) and link["SHA256"] == video["sha256"]
              and link["方式"] == "hardlink" and int(link["帧数"]) == n, "wrong delivery")
        geo.history.link(pins, path, video["sha256"])
        q = [z for z in rows if z["group"] == group]
        reference = None
        for lang in dwell.LANG:
            track = [z for z in source if z["group"] == group and z["edition"] == lang]
            candidate, intervals = propose(group, track, q, n)
            check(reference is None or intervals == reference, "edition clocks differ")
            reference = intervals
            key = f"{int(group):02d}_{family}__{lang}.srt"
            with TemporaryDirectory() as tmp:
                docs[key] = test_srt(Path(tmp), candidate, intervals, n, style, fonts)
            bindings.append(dict(group=group, edition=lang, srt=key, sha256=sha(docs[key]), pages=len(track),
                                 use_with_none=str(path), none_sha256=video["sha256"], checked_frames=n,
                                 changed_media=False, upload=False, human_approved=False))
        for (a, b), z in zip(reference, q, strict=True):
            if (a, b) != (int(z["first"]), int(z["end"])):
                changes.append(dict(group=group, event=z["event"], request=z["request"], page=z["page"],
                                    previous_first=z["first"], previous_end=z["end"], first=a, end=b,
                                    start_ms=ms(a), end_ms=ms(b), word_change=False, audio_change=False))
    summary = dict(groups=2, sidecars=len(bindings), language_pairs=len(changes), changed_text=0,
                   checked_frames=sum(z["checked_frames"] for z in bindings), human_approved=False,
                   render_allowed=False, upload=False, media_changed=False,
                   scope="External dialogue caption trials for the exact NONE files, not native glyph timing. "
                         "The player may round differently. Do not layer over JA or ZH. Disable to revert.")
    out = stages.policy.outputs(summary, pins, CHANGES=changes, BINDINGS=bindings)
    out.update(docs)
    out["SHA256SUMS.txt"] += "".join(f"{sha(v)}  {k}\n" for k, v in sorted(docs.items())).encode()
    return out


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
