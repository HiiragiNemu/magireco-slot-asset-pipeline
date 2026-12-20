"""Prediction only: tell apart three border clocks without inferring the base from the border."""
import argparse
from itertools import combinations
from pathlib import Path

import numpy as np

from . import audit_native416_news_visibility_bounds as bounds
from .audit_final_media_history import check, sha

geo, fam, stages, clocks = bounds.geo, bounds.fam, bounds.stages, bounds.clocks
OUT = "native416_news_phase_controls_v573_20261216"
V567 = "32ED5C23D3B9FFEE3D2770395ADA7A7FA236F55C44B9AEAE7A3A1C05A2F242DE"
LOOP = "patch:1507"
BASE = ("patch:1498", "patch:1499")


def end_index(played, prefix, period):
    check(played > prefix >= 0 and period > 0, "last frame outside loop")
    return (played - 1 - prefix) % period


def score(y, offsets):
    check(y.dtype == np.uint8 and y.ndim == 2 and y.shape[1] > 0 and
          len(offsets) == 3 and 0 <= offsets[0] < offsets[1] < offsets[2] < len(y), "bad phase indices")
    a, b, c = y[list(offsets)].astype(np.int16)
    return [int(np.count_nonzero(np.abs(left-right) > 32)) for left, right in combinations((a, b, c), 2)]


def nearest(y, index):
    """L1 distance against every other base ordinal. Equal content is not a timing anchor."""
    check(y.dtype == np.uint8 and y.ndim == 2 and len(y) > 1 and
          0 <= index < len(y) and y.shape[1] > 0, "bad base index")
    diffs = np.abs(y-y[index].astype(np.int16)).sum(axis=1, dtype=np.int64)
    diffs[index] = np.iinfo(np.int64).max
    other = int(diffs.argmin())
    return other, int(diffs[other])


def choose(samples):
    check(len(samples) >= 3 and all(z["local"] == i for i, z in enumerate(samples)), "gapped controls")
    # Prefer separation even one frame either side. Require unique base indices on all three.
    choices = []
    for i in range(1, len(samples)-1):
        window = samples[i-1:i+2]
        sep = min(z["min_solid"] for z in window)
        margin = min(z["clear_distance"] for z in window)
        if sep > 0 and margin > 0:
            choices.append((sep, margin, -i))
    check(choices, "no unambiguous three-frame control")
    sep, margin, neg = max(choices)
    return -neg, sep, margin


def decode(root, pins, summary, masks):
    packs, bound = geo.pictures(root, pins)
    data = {}
    clear, solid = [np.ones(bounds.AREA, bool) for _ in range(2)]
    for k in sorted(bounds.prior.FRAME) + [LOOP, *BASE]:
        source = bound[k]
        color, alpha, _, info = bounds.prior.channels.planes(
            packs, dict(source, width=416, height=232), source["raw_sha256"])
        data[k] = color[:, :bounds.AREA]
        if k in bounds.prior.FRAME:
            a, b = bounds.masks(alpha)
            clear &= a
            solid &= b
        else:
            check(info["alpha_min"] == 255, "base has alpha")
    check((sha(clear), sha(solid)) == (summary["clear_sha256"], summary["opaque_sha256"]) and
          not (clear & solid).any(), "changed visibility")
    for k, y in data.items():
        mask = solid if k in bounds.prior.FRAME else clear
        data[k] = np.ascontiguousarray(y[:, mask])
        hashes = [sha(f) for f in data[k]]
        check(sha("".join(hashes).encode("ascii")) == masks[k]["ordered_sha256"] and
              len(hashes) == int(masks[k]["frames"]), "wrong mask or ordinals")
    return data


def build(root):
    pins = {}
    summary, masks, paths = geo.readback(root, pins, bounds.OUT, V567, ["SUMMARY.json", "MASKS.csv", "PATHS.csv"])
    routes, pairs = geo.readback(root, pins, *clocks.V365, ["ROUTES.csv", "BORDER_PHASES.csv"])
    layers, = geo.readback(root, pins, geo.OUT, bounds.prior.old.V351, ["PLACEMENTS.csv"])
    trace, = geo.readback(root, pins, bounds.prior.OUT, bounds.V566, ["TRACE.csv"])
    check(summary["observed"] == 0 and summary["still_held"] and not summary["render_allowed"], "revisit scope")
    y = decode(root, pins, summary, geo.keyed(masks, "identity"))
    controls, before, predicted, channels = [], [], [], {}
    for edge in paths:
        if edge["option_frames"] != "510":
            continue
        entry, option, k = (edge[field] for field in ("entry", "option", "identity"))
        route, = [z for z in routes if z["native"] == entry+"|"+option]
        check(route["selectors"] == "1|2" and route["terminal_deferred"] == edge["observed"] == "False",
              "not the short control")
        ps = [q for q in layers if q["event"] in (entry, option)]
        check(len(ps) == 6 and all(q["slot"] == "5" and q["external"] == "null_in" and
              q["cut"] == "100" and int(q["host_first"]) == int(q["event"] == entry) for q in ps), "host change")
        intro, = [q for q in ps if q["event"] == entry and q["identity"] == LOOP]
        background = sorted((q for q in ps if q["event"] == option and q["identity"] != k),
                            key=lambda q: int(q["local_first"]))
        check([(q["identity"], int(q["local_first"]), int(q["local_end"])) for q in background] ==
              [(BASE[0], 0, 260), (BASE[1], 260, 510)] and
              all(q["node_flags"] == "[1, 1, 0]" for q in background), "base placement")
        check({q["event"] for q in ps if q["identity"] == k and q["host"] == edge["host"] and
               q["node_flags"] == "[1, 1, 1]"} == {entry, option}, "border placement")
        prefix, period = int(intro["loop"]), int(intro["frames"])
        check(prefix == int(intro["local_first"]) == 28 and period == len(y[LOOP]) == 30, "intro placement")
        nominal, retained = int(edge["nominal_lead"]), int(edge["retained_lead"])
        edits = [z for z in trace if z["event"] == entry]
        check((edits[-1]["cfr_source"], int(edits[-1]["cfr_at"]), len(edits)) ==
              (LOOP, period-1, retained+1), "held clock changed")
        last = [end_index(lead, prefix, period) for lead in (nominal, retained)] + [period-1]
        contrast = score(y[LOOP], sorted(last))
        before.append(dict(row=route["row"], entry=entry, option=option, source=LOOP, border=k,
                           structural_loop=last[0], extended_loop=last[1], held_still=last[2], period=period,
                           min_delta_gt32=min(contrast), extended_vs_still_changes=int(np.count_nonzero(
                               y[LOOP][last[1]] != y[LOOP][last[2]])), observed=False))
        channels[k] = nominal, retained
    check(channels.keys() == bounds.prior.FRAME and sorted(int(q["row"]) for q in before) == [1, 50],
          "missing controls")

    # Use the same clear pixels for both colours. A deterministic 1-in-32 subset is a lower bound
    # on full L1 separation. Compare also to all later frames of the second, looping source.
    base = np.ascontiguousarray(np.concatenate([y[k][:, ::32] for k in BASE]))
    reference = {}
    for z in pairs:
        key = z["source"], int(z["local"]), int(z["continued"])
        check(key not in reference and int(z["reset"]) == key[1], "repeated hypothesis")
        reference[key] = int(z["delta_gt32"])
    for i in range(100):
        other, dist = nearest(base, i)
        scores, previous = [], []
        for k, (nominal, retained) in sorted(channels.items()):
            positions = (i, i+nominal, i+retained)
            a, b, c = score(y[k], positions)
            scores.extend([a, b, c])
            previous.extend(reference.pop((k, i, at)) for at in positions[1:])
            predicted.append(dict(identity=k, local=i, reset=i, nominal=positions[1], extended=positions[2],
                                  reset_nominal=a, reset_extended=b, nominal_extended=c, observed=False))
        controls.append(dict(local=i, clear_nearest=other, clear_distance=dist,
                             min_solid=min(scores), previous_min_rgb=min(previous), selected_phase=False))
    check(not reference and len(predicted) == 200 and len(base) == 510, "incomplete controls")
    mid, sep, margin = choose(controls)
    prior = max(controls, key=lambda z: z["previous_min_rgb"])
    result = dict(group=1, edges=len(before), candidates=len(controls), pairs=3*len(predicted),
                  previous_peak=prior["local"], previous_delta=prior["previous_min_rgb"],
                  control_mid=mid, min_gt32=sep, min_clear_l1=margin, clear_sample=base.shape[1],
                  observed=0, selected_phase=None, still_held=True, render_allowed=False,
                  upload=False, human_approved=False, media_changed=False,
                  scope="Source luma only, not a threshold for captures. Test on a registered continuous transition. "
                        "Entry loop residues do not exclude whole periods. Do not infer frame carry from shared nodes.")
    return stages.policy.outputs(result, pins, ENTRIES=before, CONTROLS=controls, PREDICTIONS=predicted)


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
