"""Check v19 subtitle periods on all rendered language triples, without relying on OCR."""
import argparse
from contextlib import ExitStack, contextmanager
from pathlib import Path
import re
import subprocess

import numpy as np

from . import report_final_media_history as report
from .audit_final_media_history import check, file_sha256, read, sha
from .audit_final_chapter_reuse import OUT as PREVIOUS

OUT = "final_subtitle_windows_v311_20261212"
W, H = 416, 232
BATCH = 48


def ass_time(text):
    h, m, s, cs = map(int, re.fullmatch(r"(\d+):(\d\d):(\d\d)\.(\d\d)", text).groups())
    return (h*3600 + m*60 + s)*1000 + 10*cs


def assays(path):
    if path.suffix == ".srt":
        return report.captions(path)
    cues = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("Dialogue:"):
            fields = line.split(",", 9)
            cues.append((ass_time(fields[1]), ass_time(fields[2]), fields[-1]))
    return cues


def cue_ranges(cues, offset, first, end):
    for start_ms, end_ms, text in cues:
        a, b = (round(t * .03) for t in (start_ms, end_ms))
        if first <= a < end:
            check(b > a and text.strip(), "empty cue")
            yield offset+a-first, offset+min(b, end)-first, text


def project(root, group, lang, total, pins):
    fam = group["family"]
    evidence = group["evidence"]
    p = Path(evidence["path"])
    report.link(pins, p, evidence["sha256"])
    obj = read(p)
    if fam != "ac1102":
        while "source_evidence" in obj:
            ref = obj["source_evidence"]
            p = Path(ref["path"])
            report.link(pins, p, ref["sha256"])
            obj = read(p)
    paths = []
    if fam == "ac0908":
        # The v102 edit reuses the row-52 opening/ending once. The premia
        # overlay is game text, not an external JA/ZH cue in this schedule.
        clips = [(52, 0, 139)] + [(r, 139, 409 if r != 57 else 340) for r in range(52, 58)]
        clips.append((52, 409, 650))
        offset = 165
        for route, a, b in clips:
            srt, = root.glob(f"manual_review_candidates_v27_ac0908_option_routes_20260725/route_{route}"
                             f"/ac0908_full_no_bgm_editions_v1/subtitles/*__{lang}.srt")
            paths.append((srt, offset, a, b))
            offset += b-a
        check(offset == 2096 and obj["frames"] == total, "v102 cut schedule")
    elif fam == "ac0911":
        inp = root / "no_bgm_editions_v157_ac0911_exhaustive_authoritative_20260824/manifests/PRODUCTION_MANIFEST.json"
        report.link(pins, inp, "627AF80505E662D8774A8CC58C1EAA54AD01713892A0D0BB2B5AEA8CED93DC97")
        plan = read(inp)
        for item, cut in zip(plan["edition_source_inputs"][lang], plan["chapters"], strict=True):
            check(item["event"] == cut["event"] and item["frames"] == cut["frames"], "v157 cut drift")
            part = Path(item["path"])
            if part.parent.name == "video":
                srt, = (part.parents[1] / "subtitles").glob(f"*__{lang}.srt")
                paths.append((srt, cut["start_frame"], item["start_frame"], item["end_frame_exclusive"]))
            else:
                check(item["event"][-3:] in {"007", "013", "014", "015", "016"}, "v157 unknown input")
    elif group["evidence"]["kind"] == "chapter_padding_revision":
        plan = p.parent / "PLAN_SNAPSHOT.json"
        report.link(pins, plan)
        sources, = [e["sources"] for e in read(plan)["editions"] if e["edition"] == lang]
        check(len(sources) == 3 and sources[-1]["video_frames"] == 30, "result cut drift")
        offset = 0
        for src in sources[:2]:
            srt, = (Path(src["path"]).parents[1] / "subtitles").glob(f"*__{lang}.srt")
            paths.append((srt, offset, 0, src["video_frames"]))
            offset += src["video_frames"]
        check(offset+30 == total, "unexpected chapter duration")
    else:
        files = [path for pattern in [f"manifests/*_{lang}.ass", f"*/subtitles/*__{lang}.srt",
                                      f"subtitles/*__{lang}.srt"] for path in p.parent.glob(pattern)]
        path, = files
        paths.append((path, 0, 0, total))
    out = []
    for path, offset, first, end in paths:
        report.link(pins, path)
        out.extend(cue_ranges(assays(path), offset, first, end))
    check(out and all(0 <= a < b <= total for a, b, _ in out), f"cue schedule {fam}:{lang}")
    return out


@contextmanager
def reader(path):
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0:v:0",
                          "-vf", "extractplanes=y", "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
    try:
        yield p.stdout
        check(not p.stdout.read(1), f"extra frames: {path}")
        check(p.wait(timeout=20) == 0 and not p.stderr.read(), f"decode error: {path}")
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        p.stdout.close()
        p.stderr.close()


def compare(paths, total):
    with ExitStack() as stack:
        streams = [stack.enter_context(reader(p)) for p in paths]
        values = []
        for start in range(0, total, BATCH):
            n = min(BATCH, total-start)
            images = [np.frombuffer(s.read(n*H*W), np.uint8).reshape(n, H, W) for s in streams]
            # Use all visible luma pixels: the crop is not assumed to be a fixed band.
            values.append(np.stack([np.count_nonzero(np.abs(np.subtract(images[i], images[j],
                                    dtype=np.int16)) >= 60, axis=(1, 2))
                                    for i, j in ((0, 1), (0, 2), (1, 2))], axis=1))
        return np.concatenate(values)


def run(root):
    base = root / report.qa.OUTPUT
    pins = {}
    index = base / "MEDIA.csv"
    report.link(pins, index, "3094DE86224F8E57896ACBB8814F80B59B48BC1C986433A08F03E899543E3A0B")
    tails = root / PREVIOUS / "TAILS.csv"
    report.link(pins, tails, "EF7EF2966A096A9151A1D661F210F4A6EA0D8BF0604EE12CF38459C6244D54C8")
    records = {x["sha256"]: x for x in read(index) if x["current_v19"] == "True"}
    schedule = {}
    groups = [g for g in report.read_plan(report.PLAN)["groups"] if len(g["media"]) == 3]
    for group in groups:
        f = group["family"]
        total = int(records[group["media"][0]["sha256"]]["frames"])
        schedule[f] = {l: project(root, group, l, total, pins) for l in ("ja", "zh")}
    return groups, records, schedule, read(tails), pins


def measure(root):
    groups, records, schedule, tails, pins = run(root)
    out = root / OUT
    out.mkdir(exist_ok=True)
    metrics = {}
    for group in groups:
        f = group["family"]
        entries = {x["edition"]: records[x["sha256"]] for x in group["media"]}
        total = int(entries["none"]["frames"])
        paths = []
        for lang in ("none", "ja", "zh"):
            row = entries[lang]
            path = Path(row["canonical_for_audit"])
            report.link(pins, path, row["sha256"])
            paths.append(path)
        # Compact per-frame observations only, never copies of the original media.
        values = compare(paths, total)
        metrics[f] = values
        print(f, total, [len(v) for v in schedule[f].values()], (values >= 100).sum(axis=0).tolist(), flush=True)
    return out, schedule, tails, pins, metrics


def runs(mask):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return [(int(i), int(j)) for i, j in zip(edges[::2], edges[1::2])]


def safe_windows(tails, metrics):
    """Never propose removing both a repeat and its only directly checked witness.

    The silent span is not a cut instruction. Reserve frames on both sides for
    subtitle rounding, audio boundaries and the shared transition.
    """
    marked = {f: np.zeros(len(data), dtype=bool) for f, data in metrics.items()}
    output = []
    for item in tails:
        f = item["family"]
        a, b, n = (int(item[k]) for k in ("earlier_start_frame", "later_start_frame", "silent_caption_free_frames"))
        check(a+n <= b and b+n <= len(metrics[f]), "overlap or extent error")
        delta = ((metrics[f][a:a+n] >= 10) | (metrics[f][b:b+n] >= 10)).any(axis=1)
        candidate = ~delta & ~marked[f][a:a+n]
        candidate[:2] = False
        candidate[-2:] = False
        windows = [(i, j) for i, j in runs(candidate) if j-i >= 30]
        for i, j in windows:
            marked[f][b+i:b+j] = True
        output.append(dict(**item, edition_difference_frames=int(delta.sum()),
                           remaining_nonchained_frames=sum(j-i for i, j in windows),
                           earlier_keep="|".join(f"{a+i}:{a+j}" for i, j in windows),
                           later_review="|".join(f"{b+i}:{b+j}" for i, j in windows)))
    for row in output:
        for span in filter(None, row["earlier_keep"].split("|")):
            lo, hi = map(int, span.split(":"))
            check(not marked[row["family"]][lo:hi].any(), "witness removed")
    return output


def inspect_schedule(schedule, metrics):
    check(schedule.keys() == metrics.keys(), "family drift")
    cues, conflicts = [], []
    for f, languages in schedule.items():
        plane = metrics[f]
        check(plane.ndim == 2 and plane.shape[1] == 3, "wrong channels")
        active = np.zeros(len(plane), dtype=np.int32)
        for i, (ja, zh) in enumerate(zip(languages["ja"], languages["zh"], strict=True), 1):
            check(ja[:2] == zh[:2], f"edition window drift {f} {i}")
            start, end = zh[:2]
            check(0 <= start < end <= len(active) and end-start > 4, "invalid window")
            active[start:end] += 1
            result = plane[start+2:end-2]
            minimum = int(result.min())
            cues.append(dict(family=f, cue=i, first_frame=start, end_exclusive=end,
                             ja_text_sha256=sha(ja[2].encode()), zh_text_sha256=sha(zh[2].encode()),
                             min_pixels_y_delta_60=minimum,
                             status="SIGNAL" if minimum >= 10 else "RECHECK"))
        for first, end in runs(active > 1):
            conflicts.append(dict(family=f, first_frame=first, end_exclusive=end,
                                  start_sec=round(first/30, 3), end_sec=round(end/30, 3),
                                  frames=end-first, concurrent_max=int(active[first:end].max()),
                                  basis="PROJECTED_CUE_OVERLAP_NOT_PROOF_OF_COLLISION"))
        outside = np.convolve(active > 0, np.ones(5, dtype=int), mode="same") == 0
        check(not np.any(plane[outside, 2] >= 10), f"unexpected ja/zh differential: {f}")
    return cues, conflicts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--reuse-verified", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    out = root / OUT
    if args.reuse_verified:
        groups, records, schedule, tails, pins = run(root)
        for group in groups:
            for row in group["media"]:
                record = records[row["sha256"]]
                report.link(pins, Path(record["canonical_for_audit"]), record["sha256"])
        check(read(out / "INPUTS.json") == pins, "inputs differ")
        check(file_sha256(out / "LUMA_COUNTS.json") ==
              "BBA1CB568273097532F2DBA8056A11D1938C038CFBD3C1A31C5EFA2450E5B9C1", "metrics drift")
        metrics = {f: np.array(items) for f, items in read(out / "LUMA_COUNTS.json").items()}
    else:
        out, schedule, tails, pins, metrics = measure(root)
    check(len(metrics) == 22 and sum(map(len, metrics.values())) == 135038, "missing triples")
    cues, conflicts = inspect_schedule(schedule, metrics)
    guard = safe_windows(tails, metrics)
    summary = dict(triples=len(metrics), frame_positions=sum(map(len, metrics.values())),
                   scheduled_intervals=len(cues), without_consistent_signal=sum(x["status"] != "SIGNAL" for x in cues),
                   overlapping_families=sorted({z["family"] for z in conflicts}),
                   shared_tail_review_frames={f: sum(z["remaining_nonchained_frames"] for z in guard
                                                      if z["family"] == f) for f in sorted({z["family"] for z in guard})},
                   tail_language_delta=sum(z["edition_difference_frames"] for z in guard),
                   premia_3511_ja_zh_difference_peak=int(metrics["ac0908"][3237:3417, 2].max()),
                   manual_review_required=True, permission_to_cut=False)
    artifacts = {"SUMMARY.json": report.json_bytes(summary), "INPUTS.json": report.json_bytes(pins),
                 "LUMA_COUNTS.json": report.json_bytes({f: v.tolist() for f, v in metrics.items()}),
                 "CUES.csv": report.csv_bytes(cues), "OVERLAPS.csv": report.csv_bytes(conflicts),
                 "GUARDED_TAILS.csv": report.csv_bytes(guard)}
    artifacts["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(artifacts.items())).encode()
    report.save(out, artifacts)
    print(summary)
    print("SHA256SUMS", file_sha256(out / "SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
