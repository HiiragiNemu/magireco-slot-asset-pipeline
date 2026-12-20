"""Identify the input ordinals that survived in ten held ac7205 chapters. All trials stay in RAM."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_news_terminal_pairs as terminal
from . import audit_native416_overlay_cadence as cadence
from .audit_final_media_history import check, sha

geo, fam, stages, clocks = terminal.geo, terminal.fam, terminal.stages, terminal.previous
OUT = "native416_news_legacy_ordinals_v565_20261216"
V346 = "70FB01983CBF2F9673CB4EA14C1FF90A344185E1B195F82B24DC8466BA0E5F8B"
V351 = "5891EC1B46EF67E96479CEA096071603A474CDAB8BCB76AC0CBBD89CF5F48EB6"
WIDTH, HEIGHT = 416, 232


def unpack(raw, n):
    # Two independent 16-bit counters (G remains zero); ffmpeg's gbrp order is G,B,R.
    markers = np.frombuffer(raw, "u1").reshape(n, 3, 16, 2, 8)
    check((markers == markers[:, :, :1, :, :1]).all() and not markers[:, 0].any(), "marker corruption")
    _, base, overlay = markers[:, :, 0, :, 0].astype(int).transpose(1, 0, 2)
    result = [p[:, 0]+256*p[:, 1]-1 for p in (base, overlay)]
    check(all(np.min(x) >= 0 and np.all(x[1:] >= x[:-1]) for x in result), "missing or reversed source")
    return result


def markers(graph, first, n):
    """Retain the actual input PTS, durations, trim and concat. No video content used in the test cards."""
    args, filters = graph
    painted = []
    check(len(filters) == 7, "unexpected graph")
    for i, flt in enumerate(filters):
        if i in (0, 1, 4):
            k = i if i != 4 else 2
            token = f"[{k}:v:0]"
            check(flt.startswith(token), "unbound marker source")
            value = "N+"+str((first if k == 1 else 0)+1)
            stripe = f"if(lt(X,8),mod({value},256),floor(({value})/256))"
            red, blue = (stripe, "0") if k == 2 else ("0", stripe)
            code = f"crop=16:16,format=gbrp,geq=r='{red}':g='0':b='{blue}',"
            flt = token+code+flt[len(token):]
        painted.append(flt.replace("format=yuv420p[v]", "format=gbrp[v]"))
    raw = cadence.pipeline(args, painted, "-fps_mode", "passthrough", "-pix_fmt", "gbrp", "-f", "rawvideo")
    return unpack(raw, n)


def encode(raw):
    # The old encoder consumed a live filter. Freeze raw values first to isolate the EOF fork.
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "rawvideo", "-pix_fmt", "yuv420p",
           "-s", "416x232", "-r", "30/1", "-i", "-", "-map", "0:v:0", "-c:v", "libx264",
           "-preset", "slow", "-crf", "14", "-pix_fmt", "yuv420p", "-frames:v", str(len(raw)), "-f", "h264", "-"]
    data = subprocess.check_output(cmd, input=raw.tobytes(), timeout=120)
    return cadence.frames(cadence.media.decode(data, fmt="yuv420p"), len(raw))


def select_trial(held, raw, exact, fork, archived):
    """Do not decide from pixel similarity, previous replay status, or an arbitrary last legacy iteration."""
    options = [("CFR_LAST", exact[-1]), ("PAD_PREVIOUS", raw[-2])] if fork else [("LEGACY", raw[-1])]
    results = []
    for label, frame in options:
        trial = raw.copy()
        trial[-1] = frame
        compared = encode(trial)
        diff = np.flatnonzero((held != compared).any(axis=1))
        results.append(dict(trial=label, input_sha256=sha(trial), decoded_sha256=sha(compared), changed=len(diff),
                            matches=not len(diff), last_raw=sha(trial[-1]), previous_raw=sha(trial[-2])))
    check(sum(t["matches"] for t in results) == 1 and sum(t["input_sha256"] == archived for t in results) == 1,
          "ambiguous or unmatched tail")
    winner, = [t for t in results if t["matches"]]
    return winner, results


def project(old, fixed, n, length, variant):
    bg, border = [x.copy() for x in old]
    expected, all_frames = np.minimum(np.arange(n), length-1), np.arange(n)
    check(np.array_equal(fixed[0], expected) and np.array_equal(fixed[1], all_frames), "CFR control failed")
    if n == length:
        check(variant in ("CFR_LAST", "PAD_PREVIOUS") and
              (bg[-1], border[-1]) in [(n-1, n-1), (bg[-2], border[-2])], "unhandled EOF")
        if variant == "CFR_LAST":
            bg[-1] = border[-1] = n-1
        else:
            bg[-1], border[-1] = bg[-2], border[-2]
    else:
        check(variant == "LEGACY" and n > length, "unexpected cut")
    check(np.array_equal(bg[:-1], expected[:-1]) and 0 <= expected[-1]-bg[-1] <= 1
          and np.all((0 <= all_frames-border) & (all_frames-border <= 2)), "timing beyond modeled range")
    return bg, border


def measure(root, pins, refs, held, chapter, changes, cache, rows):
    event, n, offset = chapter["event"], int(chapter["frames"]), int(chapter["first"])
    p = root/cadence.OLD["ac7205"]/"_event_clean_visuals"/event/"render_manifest.json"
    geo.history.link(pins, p, refs[str(p)])
    doc, details, proof = cadence.evidence(p, pins, cache)
    check(doc["event"] == event and doc["render_frame_count"] == n and offset+n == int(chapter["end"])
          and sha(held) == chapter["delivered_yuv"] and
          refs[proof["output"]] == proof["output_sha256"] and
          refs[proof["source_manifest"]["path"]] == proof["source_manifest"]["sha256"], "wrong input or edit")
    check([z["screen"] for z in rows] == ["False", "False", "True"] and
          all(t["source_sha256"] == z["legacy_sha256"] and t["dgm_name"] == z["name"]
              and int(z["frames"]) == t["source_frame_count"]
              for z, t in zip(rows, doc["clips"], strict=True)), "layer/source conflict")
    first, second, frame = [int(z["frames"]) for z in rows]
    length = first+second
    check(n <= frame and length <= n, "unexpected original duration")
    legacy = cadence.legacy_graph(doc, details)
    fixed = cadence.render.timed_overlay_graph(doc["composition_plan"], details, "30/1", WIDTH, HEIGHT,
                                                n, doc["render_duration_ms"], "yuv420p")
    raw, exact = cadence.raw_graph(legacy, n), cadence.raw_graph(fixed, n)
    check(sha(exact) == chapter["revised_raw"], "CFR reference changed")
    winner, trials = select_trial(held, raw, exact, length == n, chapter["previous_raw"])
    original, = [t for t in trials if t["input_sha256"] == chapter["previous_raw"]]
    bg, border = project(markers(legacy, first, n), markers(fixed, first, n), n, length, winner["trial"])
    # The historic DELTA rows were sampled separately from the x264 run.
    by_frame = {int(z["frame"]): z for z in changes if z["event"] == event}
    check(len(by_frame) == int(chapter["different"]), "delta census")
    decoded = []
    for i in range(n):
        actual = raw[i]
        if i == n-1 and length == n:
            actual = raw[-2] if winner["trial"] == "PAD_PREVIOUS" else exact[i]
        reference = original["last_raw"] if i == n-1 else sha(raw[i])
        if i in by_frame:
            z = by_frame[i]
            check(int(z["global_frame"]) == offset+i and z["old_sha256"] == reference and
                  z["revised_sha256"] == sha(exact[i]), "raw ledger mismatch")
        else:
            check(reference == sha(exact[i]), "missing raw delta")
        changed = not np.array_equal(actual, exact[i])
        check(changed == bool(border[i] != i or bg[i] != min(i, length-1)), "marker/raw disagreement")
        decoded.append(dict(event=event, frame=i, global_frame=offset+i, held_base=int(bg[i]),
                            cfr_base=min(i, length-1), held_border=int(border[i]), cfr_border=i,
                            border=rows[-1]["identity"], old_reference=i in by_frame, differs=changed))
    stats = dict(event=event, start=offset, frames=n, background_frames=length, overlay=rows[-1]["identity"],
                 old_delta=len(by_frame), aligned_delta=sum(z["differs"] for z in decoded),
                 border_skipped_slots=n-len(set(border)), base_skipped_slots=length-len(set(bg)),
                 old_replay=chapter["replay_identical"], reference=original["trial"], exact=winner["trial"],
                 raw_sha256=winner["input_sha256"], delivered_yuv=winner["decoded_sha256"], still_held=True)
    return stats, decoded, [dict(event=event, **t) for t in trials]


def build(root):
    pins, cache = {}, {}
    archive, delta, refs = geo.readback(root, pins, cadence.OUT, V346, ["CHAPTERS.csv", "DELTA.csv", "INPUTS.json"])
    places, = geo.readback(root, pins, geo.OUT, V351, ["PLACEMENTS.csv"])
    files, = geo.readback(root, pins, clocks.OUT, terminal.V562, ["FILES.csv"])
    path, = [Path(z["path"]) for z in files if z["edition"] == "none" and z["hold"] == "True"]
    geo.history.link(pins, path, next(z["sha256"] for z in files if z["edition"] == "none"))
    yuv = cadence.frames(cadence.media.decode(path, fmt="yuv420p"), 3827)
    layers = defaultdict(list)
    for z in places:
        if z["event"].startswith("ac7205_"):
            layers[z["event"]].append(z)
    stats, frames, trials = [], [], []
    for c in archive:
        if c["family"] == "ac7205":
            a, b = int(c["first"]), int(c["end"])
            s, trace, attempts = measure(root, pins, refs, yuv[a:b], c, delta, cache, layers[c["event"]])
            stats.append(s)
            frames.extend(trace)
            trials.extend(attempts)
    check([z["global_frame"] for z in frames] == list(range(2212)) and
          len(stats) == len(layers) == 10 and Counter(z["exact"] for z in stats) == {"LEGACY": 4, "PAD_PREVIOUS": 6}
          and [z["event"] for z in stats if z["reference"] != z["exact"]] == ["ac7205_021"],
          "changed evidence boundary")
    summary = dict(group=1, chapters=len(stats), frames=len(frames), exact_replays=sum(z["matches"] for z in trials),
                   base_skips=sum(z["base_skipped_slots"] for z in stats),
                   border_skips=sum(z["border_skipped_slots"] for z in stats),
                   old_comparison=sum(z["old_delta"] for z in stats), corrected_comparison=sum(z["aligned_delta"] for z in stats),
                   render_allowed=False, human_approved=False, upload=False, still_held=True, media_changed=False,
                   scope="In-memory reconstruction of the existing held file, not native playback or alpha. "
                         "Skipped slots relative to the same edit with integer input clocks; not unique content counts.")
    return stages.policy.outputs(summary, pins, CHAPTERS=stats, ORDINALS=frames, TRIALS=trials)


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
