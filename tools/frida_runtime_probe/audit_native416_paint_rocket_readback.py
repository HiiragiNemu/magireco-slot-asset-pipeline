"""Confirm phase holds in the actual six review files, outside the subtitle band. Never render."""
import argparse
from pathlib import Path

import numpy as np

from . import audit_native416_paint_rocket_phase_map as mapping
from . import audit_native416_review_burn_coverage as coverage
from .audit_final_media_history import check, sha

geo, fam, audit = mapping.geo, mapping.fam, mapping.audit
OUT = "native416_paint_rocket_readback_v576_20261216"
V575 = "D70E169F2980EA15204FF5F16D428ABE51F7CB74205517C95511F77E268E06F5"
V549 = "9DC8A84CA4D89DA5391924EA35C738976CE57E6913B438DB745A0801A13D3366"
WIDTH, TOP = 416, 192


def differences(cycle, frames):
    """Absolute luma error versus every ordinal. Widen *before* subtraction."""
    check(cycle.ndim == frames.ndim == 2 and cycle.shape[1] == frames.shape[1] > 0 and
          len(cycle) >= 2 and len(frames) and cycle.dtype == frames.dtype == np.uint8, "bad comparison")
    bank = cycle.astype(np.int16)
    return np.vstack([np.abs(bank-row).sum(axis=1, dtype=np.int64) for row in frames])


def evidence(loss, prev, alternative):
    check(loss.ndim == 2 and len(loss) == len(prev) == len(alternative) > 0 and
          loss.shape[1] > 1 and np.all(loss >= 0), "invalid errors")
    result = []
    for row, a, b in zip(loss, prev, alternative, strict=True):
        check(0 <= a < len(row) and 0 <= b < len(row), "out of range ordinal")
        old, nxt = int(row[a]), int(row[b])
        gap = int(np.min(np.delete(row, a)))-old
        check(gap > 0 and (nxt != old) == (a != b), "ambiguous or different retained phase")
        result.append(dict(old_error=old, requested_error=nxt, next_best_margin=gap))
    return result


def read_window(x, y, window, previous, ticks):
    g, e, lang = x["group"], window["event"], x["edition"]
    start, stop, end, size = (int(window[k]) for k in ("before", "stop", "end", "cycle"))
    check(size == 30 and size <= start < stop <= end <= len(y), "window bounds")
    ref = previous[start-size:start]
    check(len({z["picture_pair"] for z in ref}) == size and {q["event"] for q in ref} == {e} and
          [int(z["source_index"]) for z in ref] == list(range(size)), "wrong reference bank")
    old, projected = [], []
    for i, t in zip(range(start, end), ticks, strict=True):
        a, b = int(t["previous_index"]), int(t["source_index"])
        z = previous[i]
        check(t["group"] == g and t["event"] == e == z["event"] and int(t["previous"]) == i and
              (t["within"] == "True") == (i < stop) and z["held"] == "True" and
              0 <= a < size and 0 <= b < size and z["picture_pair"] == ref[a]["picture_pair"] and
              t["phase_key"] == ref[b]["picture_pair"] and (a != b) == (t["phase_hold"] == "True"),
              "phase projection not bound")
        old.append(a)
        projected.append(b)
    scores = evidence(differences(y[start-size:start], y[start:end]), old, projected)
    check(old == [29]*(end-start), "prior reference is not a hold")
    records = [dict(group=g, edition=lang, event=e, frame=i, prior=a, phase_hold=b, inside=i < stop, **v)
               for i, a, b, v in zip(range(start, end), old, projected, scores, strict=True)]
    changed = [v for v in records if v["inside"] and v["prior"] != v["phase_hold"]]
    check(len(changed) == int(window["inside"]), "incorrect mismatch count")
    return dict(group=g, edition=lang, event=e, first=start, cut=stop, end=end, count=end-start,
                holds=len(records), different=len(changed), min_margin=min(d["next_best_margin"] for d in records),
                max_old_mad=round(max(d["old_error"] for d in records)/(WIDTH*TOP), 8),
                min_request_extra_mad=round(min(d["requested_error"]-d["old_error"] for d in changed)/(WIDTH*TOP), 8),
                reference=sha(y[start-size:start].tobytes()), measured=sha(y[start:end].tobytes())), records


def build(root):
    pins = {}
    files, windows, proposals = geo.readback(root, pins, mapping.OUT, V575, ["FILES.csv", "WINDOWS.csv", "FRAMES.csv"])
    delivered, = geo.readback(root, pins, coverage.OUT, V549, ["FILES.csv"])
    frames, = geo.readback(root, pins, audit.OUT, mapping.tails.V488, ["FRAMES.csv"])
    pages, = geo.readback(root, pins, mapping.tails.prev.pg.OUT, mapping.tails.prev.burns.V480, ["PAGES.csv"])
    scope = [z for z in pages if z["group"] in ("7", "8")]
    check(len(scope) == 36 and min(int(z["y0"]) for z in scope) >= TOP and
          all(z["lost"] == "0" for z in scope), "unsafe subtitle rows")
    prior = {(t["group"], t["edition"]): t for t in delivered if t["group"] in ("7", "8")}
    bins, tests, slots = [], [], []
    for f in files:
        g, lang = f["group"], f["edition"]
        x = prior.pop((g, lang))
        path = Path(x["delivery"])
        check(f["sha256"] == x["sha256"] and Path(f["path"]).samefile(path) and
              f["frames"] == x["frames"] and x["human_approved"] == f["upload"] == "False", "not in delivery")
        geo.history.link(pins, path, f["sha256"])
        n = int(f["frames"])
        before = [z for z in frames if z["group"] == g]
        check(coverage.verify_streams(path, n, x["subtitle_band"], x["aac"]) == x["probe_sha256"]
              and len(before) == n, "different technical status")
        y = audit.src.legacy.decode(path, n)[:, :WIDTH*TOP]
        bins.append(dict(x, original=f["path"], samefile=True, exact_pts=True, upload=False))
        for w in windows:
            if w["group"] == g:
                note, rows = read_window(x, y, w, before, [u for u in proposals if u["event"] == w["event"]])
                tests.append(note)
                slots.extend(rows)
        del y
    check(not prior and len(tests) == 12 and len(slots) == 3*len(proposals) == 753 and
          sum(z["different"] for z in tests) == 3*146 and len({z["aac"] for z in bins}) == 2, "lost controls")
    result = dict(groups=2, files=len(bins), windows=len(windows), frames=len(proposals), checked=len(slots),
                  min_margin=min(z["min_margin"] for z in tests), max_hold_mad=max(z["max_old_mad"] for z in tests),
                  min_requested_extra_mad=min(z["min_request_extra_mad"] for z in tests),
                  rows=TOP, render_allowed=False, media_changed=False, human_approved=False, upload=False,
                  scope="All three editions refer to the same previous phase in their own uncaptioned region. "
                        "A pixel check on the encoded product, not evidence that the game stops refreshing.")
    return fam.stages.policy.outputs(result, pins, FILES=bins, MATCHES=slots, WINDOWS=tests)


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
