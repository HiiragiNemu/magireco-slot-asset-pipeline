"""Compare every group 27 loop restart with both source clocks and all three supplied editions."""

import argparse
import subprocess
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_branch_loop_delivery as loops
from .audit_final_media_history import check, sha

old, bg, br, geo, ass, history = loops.old, loops.bg, loops.br, loops.geo, loops.ass, loops.history
OUT = "ac4901_loop_phase_v388_20261213"
V382 = "6D7C2499AD7B347CF8FAF4023D2FD7C0D074C994B653879DA15FFCB4B9232031"
F = "ac4901"
PERIODS = {30: (45, 75, 120), 60: (65, 125, 140), 50: (30, 80, 142)}


def reload(sequence, count):
    """First two display ticks use ordinal zero. Restart the error model for *each* split."""
    check(1 < count <= len(sequence), "invalid restart")
    return sequence[[0]+list(range(count-1))]


def balanced(items):
    """Keep the select expression below the parser recursion bound."""
    check(bool(items), "empty select")
    if len(items) == 1:
        return items[0]
    middle = len(items)//2
    return "("+balanced(items[:middle])+"+"+balanced(items[middle:])+")"


def sections(source, windows):
    last, count, expr = 0, 0, []
    for q in windows:
        a, b = int(q["file_first"]), int(q["file_end"])
        check(last <= a < b and b-a == int(q["required_loop"]), "window collision")
        expr.append(f"between(n,{a},{b-1})")
        last, count = b, count+b-a
    check(len(expr) == 108 and count == 4392, "wrong replay schedule")
    cmd = [*old.FF, "-xerror", "-i", str(source), "-map", "0:v:0", "-vf", "select='"+balanced(expr)+"'",
           "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    try:
        for q in windows:
            n = int(q["required_loop"])
            raw = proc.stdout.read(n*old.FRAME)
            check(len(raw) == n*old.FRAME, "short delivery")
            yield np.frombuffer(raw, "u1").reshape(n, old.FRAME)
        check(not proc.stdout.read(1) and proc.wait(timeout=30) == 0, "capture or count drift")
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def split(a, b):
    period = b-a
    check(period in PERIODS and PERIODS[period][:2] == (a, b), "unknown period")
    stop = PERIODS[period][-1]
    return [(lo, min(lo+period, stop)) for lo in range(b, stop, period)]


def cycle_data(w, part, prior, clocks, pins):
    e = w["event"]
    a, b, end = (int(w[k]) for k in ("loop", "first_pass_end", "end"))
    spans = split(a, b)
    check(w["disposition"] == "LOOP_EMITTED_RECHECK_PTS" and int(w["missing_loop"]) == 0 and
          end == spans[-1][1] == part["presentation_frames"] == int(prior["frames"]) and
          int(w["file_first"]) == int(prior["start"])+b and not part["underlay_unit_id"] and
          all(z["parent_host_end_frame_inclusive"] < b for z in part["subtitles"]), "changed clock")
    layer = part["layers"][0]
    check(w["asset"] == str(layer["source"]["global_index"]) and layer["source"]["sha256"] == w["sha256"] and
          layer["source"]["frame_count"] == b-a and layer["parent_z2d"] == w["host"] and
          all(max(v["event_end_frame_inclusive"] for v in q["loop_aware_render_segments"]) < b
              for q in part["layers"][1:]), "other picture in window")
    actual = layer["loop_aware_render_segments"]
    loops.emitted(actual, a, [i % (b-a) for i in range(end-a)])
    check([(q["event_start_frame"], q["event_end_frame_inclusive"]+1)
           for q in actual[1:]] == spans, "restart order")
    paths, errors = [], set()
    for q in part["layers"]:
        path = Path(q["source"]["path"])
        digest = history.link(pins, path, q["source"]["sha256"])
        check(clocks[digest]["color_alpha_clock"] == "MISSING_TICK_1", "different source clock")
        if int(clocks[digest]["demux_errors"]):
            errors.add(path)
        paths.append(path)
    graph = old.rebuild(27, part, {e: part})
    fixed = old.ordinal(graph, len(paths), 0)
    check(sha(graph.encode()) == w["old_graph_sha"] == prior["old_graph_sha"] and
          sha(fixed.encode()) == prior["ordinal_graph_sha"], "wrong graph")
    x, y = (old.render(paths, g, end, errors) for g in (graph, fixed))
    check(sha(x) == prior["old_yuv_sha"] and sha(y) == prior["ordinal_yuv_sha"], "render drift")
    # The optional opening shutter can overlap the first pass but not the repeat.
    # Match to the clean partner's full first pass by global ID and stream hash.
    base = y[a:b] if len(part["layers"]) == 2 else None
    records = []
    for i, (lo, hi) in enumerate(spans):
        n = hi-lo
        check(np.array_equal(y[lo:hi], y[b:b+n]) and np.array_equal(x[lo:hi], reload(y[b:hi], n)),
              "different loop phase in "+e)
        same = np.all(x[lo:hi] == y[lo:hi], axis=1)
        check(bool(same[0]), "first frame mismatch")
        records.append(dict(unit=e, source=w["asset"], period=b-a, restart=i+1,
                            first=int(prior["start"])+lo, end=int(prior["start"])+hi, count=n,
                            repeated_first=1, last_old=n-2, last_ordinal=n-1,
                            equal_pairs=int(same.sum())-1, differences=int((~same).sum()),
                            last_diff=not bool(same[-1]), old_sha=sha(x[lo:hi]), ordinal_sha=sha(y[lo:hi])))
    return records, x[b:], y[b:], base


def audit(root):
    pins = {}
    primary, index = ass.indexes(root, pins)
    media, _, _, _, _, _, parts, _ = ass.evidence(primary, index, 27, pins)
    source, = geo.readback(root, pins, loops.OUT, V382, ["WINDOWS.csv"])
    rows, clocks = geo.readback(root, pins, old.OUT, bg.states.V370, ["UNITS.csv", "SOURCE_CLOCKS.csv"])
    prior = geo.keyed([q for q in rows if q["family"] == F], "unit")
    clocks = geo.keyed(clocks, "sha256")
    windows = sorted((q for q in source if q["group"] == "27"), key=lambda q: int(q["file_first"]))
    check(len(geo.keyed(windows, "event")) == 108 and set(parts) == set(prior) and len(parts) == 220,
          "wrong edition")
    streams, measured, spans, files = {}, [], [], []
    clean, pairs = {}, []
    for lang in ("none", "ja", "zh"):
        q = media[lang]
        path = Path(q["review_file"])
        history.link(pins, path, q["sha256"])
        files.append(dict(edition=lang, path=str(path), sha256=q["sha256"]))
        streams[lang] = sections(path, windows)
    try:
        for w in windows:
            e = w["event"]
            records, x, y, base = cycle_data(w, parts[e], prior[e], clocks, pins)
            key = w["asset"], w["sha256"]
            if base is not None:
                check(key not in clean, "ambiguous first pass")
                clean[key] = {len(q): sha(base[:len(q)]) for q in
                              (base, base[:15], base[:12])}
            pairs.extend((key, seg) for seg in records)
            spans.extend(records)
            for lang, stream in streams.items():
                raw = next(stream)
                measured.append(dict(unit=e, edition=lang, first=w["file_first"], end=w["file_end"],
                                     frames=len(raw), readback_sha=sha(raw), **old.measure(x, y, raw)))
        check(all(next(s, None) is None for s in streams.values()), "extra sections")
    finally:
        for stream in streams.values():
            stream.close()
    check(len(clean) == 54 and Counter(q["asset"] for q in windows) == {k[0]: 2 for k in clean}
          and all(clean[key][seg["count"]] == seg["ordinal_sha"] for key, seg in pairs),
          "ordinal loop differs from unoccluded source")
    totals = []
    for lang in streams:
        reading = [x for x in measured if x["edition"] == lang]
        totals.append(dict(edition=lang, **{key: sum(x[key] for x in reading) for key in
                           ("frames", "changed", "closer_old", "closer_ordinal", "changed_ties",
                            "delta_ge_2", "ge_2_closer_old", "ge_2_closer_ordinal")}))
    summary = dict(family=F, group=27, units=220, tested_units=len(windows), windows=len(measured),
                   distinct_assets=len({x["asset"] for x in windows}),
                   distinct_files=len({x["sha256"] for x in windows}), segments=len(spans),
                   frames=sum(x["count"] for x in spans), equal_despite_offset=sum(x["equal_pairs"] for x in spans),
                   changed=sum(x["differences"] for x in spans), distinct_end=sum(x["last_diff"] for x in spans),
                   measured=totals, source="model bytes vs compressed decode proximity",
                   approved=False, media_changes=0, review_changes=0)
    check(Counter(x["period"] for x in spans) == {30: 72, 50: 72, 60: 36} and
          summary["distinct_files"] == 27 and summary["distinct_end"] == 180 and
          summary["changed"] == 4212 and all(q["frames"] == 4392 and q["changed"] == 4212 and
          q["delta_ge_2"] == q["ge_2_closer_old"] == 2772 for q in totals), "unexpected replay")
    return br.speech.previous.policy.outputs(summary, pins, SEGMENTS=spans, MEASURED=measured, MEDIA=files)


def run(root, mode):
    out = audit(root)
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "audit drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
