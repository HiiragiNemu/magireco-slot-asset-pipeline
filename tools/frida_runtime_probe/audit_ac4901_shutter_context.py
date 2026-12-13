"""Map conditional shutter predictions back to the actual predecessor and clear mask. No event capture."""

import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path

import numpy as np

from . import audit_ac4901_shutter_overlap as shutter
from .audit_final_media_history import check, sha

inv, geo, bc, br, bg = shutter.inv, shutter.geo, shutter.bc, shutter.br, shutter.bg
history, island = inv.history, inv.island
OUT = "ac4901_shutter_context_v392_20261213"
V391 = "2689FA0F3553003161E73DF47C54F24F724A4CAFC9DB1736F69688A206843D37"
MODELS = ("LOCAL_BLACK", "FREEZE", "ADVANCE", "ONE_TICK_LATER", "REWIND_LP", "RESTART_HOST")


def hypotheses(host, lp, intro):
    check(host["owning_gdp_layer_index"] == 5 and host["persistent_last_key"] is True and
          host["scene_start_frame"] == host["active_event_start_frame"] == 0 and
          host["scene_end_frame_inclusive"] == 122 and host["scene_loop_frame"] == 60 and
          host["motion_key_raw_flags"] == [0, 3, 1] and host["active_event_end_frame_inclusive"] == 119
          and host["scheduled_movie_frame_occurrences"] == 120 and lp != intro, "new cut")
    # Conditional only: advance past the recorded cut, without asserting ownership survives.
    seq = br.movie_clock(host["motion_key_raw_floats"], host["motion_key_raw_flags"],
                         host["scene_end_frame_inclusive"]+1, host["scene_loop_frame"], 126)
    a = [t-60 for t in seq[119:]]
    check(seq[:120] == list(range(120)) and a == [59, 60, 61, 62, 0, 1, 2], "unknown phase")
    return dict(zip(MODELS, [(None, []), (lp, [a[0]]*5), (lp, a[1:6]), (lp, a[2:7]),
                             (lp, list(range(5))), (intro, seq[:5])], strict=True))


def bind(q, ref, positions, scene, clock):
    e, nxt = q["event"], q["next"]
    check(q["actual_display"] == "False" and q["state"] == "POSSIBLE_UNDER_SHUTTER" and
          nxt in inv.SHUTTERS and q["row"] == ref["row"] and ref["previous"] == scene["event"] ==
          clock["event"] == e and ref["event"] == nxt and ref["prior_layer"] == "5" and
          ref["requested_roots"] == "[11, 35, 36]" and ref["new_movie_layers"] == "[11]" and
          ref["previous_flags"] == "[[0, 3, 1]]" and ref["old_owner_verified"] ==
          ref["switch_tick_verified"] == ref["release"] == "False", "handoff mismatch")
    route = [x for x in positions if x["row"] == q["row"]]
    check(len(route) == 4 and route[-2]["event"] == route[-1]["previous"] == e and
          route[-1]["event"] == route[-2]["following"] == nxt and not route[-1]["following"] and
          route[-1]["unit"] == "ac4901_105" and str(route[-1]["selector"]) == ref["selector"] and
          str(route[-1]["index"]) == ref["position"] and str(route[-2]["index"]) == ref["prior_position"],
          "misbound route")
    lower = [x for x in scene[bc.VISIBLE] if x["owning_gdp_layer_index"] == 5]
    check(len(lower) == 2 and scene["presentation_frame_count"] == 120 and
          all(x in lower or x["event_end_frame_inclusive"] < 60 for x in scene[bc.VISIBLE]) and
          all(x["effective_renderer_state"] == 1 and tuple(x["virtual_layer_rect_ltrb"]) == bg.CROP
              for x in lower), "extra underlying layer")
    host, = [x for x in clock["parent_z2d_schedules_in_gfdirection_order"] if x["owning_gdp_layer_index"] == 5]
    for x, seg, start, count in zip(reversed(lower), host["render_segments"], (0, 60), (60, 63), strict=True):
        check(x["parent_z2d"] == host["parent_z2d"] and x["source_name"] == seg["source_name"] and
              x["event_start_frame"] == seg["event_start_frame"] == start and
              x["event_end_frame_inclusive"] == seg["event_end_frame_inclusive"] == start+59 and
              x["source"]["frame_count"] == count and seg["source_progression"] == "increment_1" and
              seg["source_start_frame"] == 0 and seg["source_end_frame_inclusive"] == 59, "invalid layer")
    lp, intro = [x["source"]["global_index"] for x in lower]
    check(lp == int(q["source"]), "changed continuation")
    return hypotheses(host, lp, intro)


def paint(top, lower):
    rgb, alpha = top
    check(len(lower) == 5 and len(rgb) == len(alpha) >= 5, "incomplete prediction")
    return np.stack([geo.duo.source_over(lower[t], rgb[t], alpha[t]) for t in range(5)])


def contrast(a, b, alpha):
    check(a.shape == b.shape == (*alpha.shape, 3) and len(a) == 5 and
          a.dtype == b.dtype == alpha.dtype == np.uint8, "incompatible traces")
    d = np.max(np.abs(a.astype(np.int16)-b), axis=3)
    check(not np.any(d[alpha == 255]), "different shutter")
    nonzero = np.count_nonzero(d, axis=(1, 2))
    open_only = np.count_nonzero((d > 0) & (alpha == 0), axis=(1, 2))
    strong = np.count_nonzero((d >= 16) & (alpha == 0), axis=(1, 2))
    return dict(changed=nonzero.tolist(), open_changed=open_only.tolist(), open_delta16=strong.tolist(),
                best_tick=int(strong.argmax()) if strong.any() else "",
                max_delta16=int(strong.max()), exact_tie=not nonzero.any())


def predict(q, choices, assets, raw, old, late):
    lp = int(q["source"])
    check(len(raw[lp]) == 63 and q["tail_sha"] == bc.fingerprint(raw[lp][60:]), "tail mismatch")
    top = assets[2417]
    frames, rows, missing, checks = {}, [], [], []
    for label, (s, idx) in choices.items():
        lower = np.zeros_like(top[0][:5]) if s is None else assets[s][0][idx]
        a = frames[label] = paint(top, lower)
        digest = sha(a)
        rows.append(dict(row=q["row"], event=q["event"], following=q["next"], model=label,
                         source=s if s is not None else "", ordinals=idx, composite=digest, rgb=[sha(x) for x in a],
                         local_peers=old.get(digest, []), actual_display=False))
        if label == "ADVANCE":
            for t, j in enumerate(idx[:3]):
                x = late[lp, j]
                check(x["newly_observed"] == "True" and not x["sampled_peer"] and
                      x["pair"] == raw[lp][j], "unverified plane")
                mask = top[1][t] == 0
                check(np.array_equal(lower[t][mask], a[t][mask]), "occluded pixels")
                missing.append(dict(row=q["row"], event=q["event"], following=q["next"], tick=t,
                                    source=lp, ordinal=j, pair=x["pair"], open_pixels=int(mask.sum()),
                                    visible_roi_sha=sha(a[t][mask]), observed=False))
    check(q["next"] in old[sha(frames["LOCAL_BLACK"])], "different local mask")
    for left, right in combinations(MODELS, 2):
        delta = contrast(frames[left], frames[right], top[1][:5])
        checks.append(dict(row=q["row"], event=q["event"], left=left, right=right, **delta))
    return rows, missing, checks


def anchors(targets, metrics):
    records = []
    for q in targets:
        pairs = [x for x in metrics if x["row"] == q["row"]]
        check(len(pairs) == 15 and {(x["left"], x["right"]) for x in pairs} == set(combinations(MODELS, 2)),
              "missing model comparison")
        single = np.array([x["open_delta16"] for x in pairs])
        check(single.shape == (15, 5) and (single >= 0).all(), "bad open region")
        for n in range(1, 6):
            options = [(int(single[:, pick].max(axis=1).min()), pick) for pick in combinations(range(5), n)]
            score = max(s for s, _ in options)
            if score:
                ticks = list(next(pick for s, pick in options if s == score))
                break
        else:
            ticks = []
        records.append(dict(row=q["row"], event=q["event"], following=q["next"],
                            worst_single=single.min(axis=0).tolist(), fewest_ticks=ticks,
                            guaranteed_open_delta16=score, phase_observed=False))
    return records


def audit(root):
    pins = {}
    scenes, _, _, pos, catalog, edges, late, lp = shutter.baseline(root, pins)
    hand, bounds = geo.readback(root, pins, island.hand.OUT, island.V380, ["HANDOFFS.csv", "SHUTTERS.csv"])
    masks, openings = geo.readback(root, pins, shutter.OUT, V391, ["MASKS.csv", "OPENINGS.csv"])
    lookup = geo.keyed([x for x in hand if x["family"] == inv.F and x["case"] == "SHUTTER"], "row")
    targets = [x for x in edges if x["state"] == "POSSIBLE_UNDER_SHUTTER"]
    check(len(targets) == len(lookup) == len({x["event"] for x in targets}) == 18 and
          {x["row"] for x in targets} == set(lookup), "lost context")
    clocks = geo.keyed(lp["events"], "event")
    models = {q["row"]: bind(q, lookup[q["row"]], pos, scenes[q["event"]], clocks[q["event"]]) for q in targets}
    sources = {s for m in models.values() for s, _ in m.values() if s is not None} | {2417, 6974}
    ids = {s["global_index"]: s for s in lp["source_catalog"].values()}
    assets, raw = shutter.local_media(root, pins, catalog, {k: ids[k] for k in sources})
    mask = shutter.overlay_contract(assets[2417][1], assets[6974][1])
    check(history.csv_bytes(masks) == history.csv_bytes(mask), "unbound masking")
    refs = [x for x in bounds if x["group"] == "27"]
    check(len(refs) == 3 and {x["event"] for x in refs} == inv.SHUTTERS, "unmapped shutter")
    for b in refs:
        priors = sorted(x["event"] for x in targets if x["next"] == b["event"])
        check(b["prior_candidates"] == str(priors) and len(priors) == int(b["rows"]) == 6 and
              b["base"] == "6974" and b["top"] == "2417" and b["top_sha256"] == ids[2417]["sha256"] and
              b["base_sha256"] == ids[6974]["sha256"] and b["release"] == b["actual_prior_verified"] ==
              "False", "prior scope")
    old = {}
    for z in openings:
        old.setdefault(z["recipe"], []).append(z["event"])
    late_by = {(int(x["source"]), int(x["ordinal"])): x for x in late}
    rows, pending, metrics = [], [], []
    for q in targets:
        traces, pairs, diffs = predict(q, models[q["row"]], assets, raw, old, late_by)
        rows.extend(traces)
        pending.extend(pairs)
        metrics.extend(diffs)
    unique = {m: len({x["composite"] for x in rows if x["model"] == m}) for m in MODELS}
    check(len(rows) == 108 and len(metrics) == 270 and len(pending) == 54 and
          len({x["pair"] for x in pending}) == 9, "incomplete projections")
    by_pair = Counter(x["pair"] for x in pending)
    check(set(by_pair.values()) == {6}, "lost association")
    windows = anchors(targets, metrics)
    summary = dict(family=inv.F, rows=len(targets), predictions=len(rows), by_model=unique, contrasts=len(metrics),
                   anchor_patterns=dict(Counter(str(q["fewest_ticks"]) for q in windows)),
                   exact_ties=sum(x["exact_tie"] for x in metrics), source_positions=len(pending),
                   unique_pairs=len(by_pair), unique_open_rois=len({x["visible_roi_sha"] for x in pending}),
                   non_black_in_local=sum(bool(x["local_peers"]) for x in rows if x["model"] != "LOCAL_BLACK"),
                   min_best_delta16=min(x["max_delta16"] for x in metrics), observed_switches=0,
                   approved=False, media_changes=0, review_changes=0)
    return br.speech.previous.policy.outputs(summary, pins, PREDICTIONS=rows, TAILS=pending, CONTRASTS=metrics,
                                             WINDOWS=windows)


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
