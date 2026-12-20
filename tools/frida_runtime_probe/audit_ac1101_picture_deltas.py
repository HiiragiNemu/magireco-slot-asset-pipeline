"""Check source ordinals, alpha and pixel deltas for ac1101, not a production compositor."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from . import audit_ac1101_picture_clocks as clocks
from .audit_final_media_history import check, sha

geo, fam, prev, alpha = clocks.geo, clocks.fam, clocks.prev, clocks.alpha
OUT = "ac1101_picture_deltas_v486_20261216"
V485 = "6B482677C4B0639030C4B626B17E321DD47A6B7DDAB9B6905E8FD8FE450F60AB"


def spans(rows, extent, parent):
    """The edit holds only the bottom image. Never let an overlay extend implicitly."""
    track = [[] for _ in range(extent)]
    for z in sorted(rows, key=lambda x: (int(x["slot"]), int(x["order"]), -int(x["tag"]))):
        check(z["default_draw"] == "True" and z["role"] in ("background", "screen_overlay"), "unbound layer")
        ranges = json.loads(z["runs"]) if parent else [[int(z["first"]), int(z["end"]), 0]]
        for a, b, offset in ranges:
            check(0 <= a < b and 0 <= offset < offset+b-a <= int(z["source_frames"]), "bad source span")
            for t in range(a, min(extent, b)):
                track[t].append((z["role"], z["identity"], offset+t-a))
    result, last = [], None
    for layers in track:
        base = tuple(x[1:] for x in layers if x[0] == "background")
        fx = tuple(x[1:] for x in layers if x[0] == "screen_overlay")
        check([z[0] for z in layers] == ["background"]*len(base)+["screen_overlay"]*len(fx),
              "unexpected foreground order")
        if base:
            last = base[-1]
        else:
            check(not parent and last is not None, "no parent base")
        result.append((last, fx, base[:-1]))
    return result


def compare(x, y):
    check(x.shape == y.shape and x.dtype == y.dtype == np.uint8 and x.ndim == 3 and x.shape[-1] == 3,
          "RGB shape mismatch")
    delta = np.abs(x.astype("i2")-y)
    return int(np.count_nonzero(delta.any(axis=-1))), int(delta.max()), round(float(delta.mean()), 8)


def compare_layers(key, store):
    (source, t), effects, _ = key
    base = store[source][0][t]
    rgb = base
    for name, i in effects:
        frame, weight = store[name]
        rgb = alpha.source_over(rgb, frame[i], weight[i])
    return base, rgb


def qframe(event, t, tick, old, pred, raw, store, chips):
    """Separate time-selection differences from pixel differences under a fixed layer order."""
    base, rgb = compare_layers(old, store)
    check(old[0] == (tick["old_source"], int(tick["old_ordinal"])) and sha(rgb) == raw["rgb"], "prior RGB")
    label = dict(event=event, local=t, draft=tick["draft"], old=tick["prior"], held=tick["held"],
                 old_rgb=raw["rgb"], ordinal_change=tick["different_in_draft"],
                 expected_rgb="", changed_base="", overlay_change="", changed_pixels="", max_channel="", mae="")
    if pred is not None:
        b, y = compare_layers(pred, store)
        check(pred[0] == (tick["expected_source"], int(tick["expected_ordinal"])), "parent base")
        px, peak, error = compare(rgb, y)
        label.update(expected_rgb=sha(y), changed_base=not np.array_equal(base, b),
                     overlay_change=old[1] != pred[1], changed_pixels=px, max_channel=peak, mae=error)
    if old[2]:
        hidden, = old[2]
        check(event in prev.INTRO and 33 <= t < 60 and hidden == ("main:2484", t-33)
              and pred == old, "unexpected occluded prefix")
        alt_base, alt = compare_layers((hidden, old[1], ()), store)
        px, peak, error = compare(rgb, alt)
        chips.append(dict(event=event, local=t, draft=tick["draft"], foreground=old[0][0],
                          underlying=hidden[0], ordinal=hidden[1], hidden_rgb=sha(alt_base),
                          changed_pixels=px, max_channel=peak, mae=error))
    return label


def build(root):
    pins = {}
    chapters, rows, frames = geo.readback(root, pins, clocks.OUT, V485, ["CHAPTERS.csv", "LAYERS.csv", "FRAMES.csv"])
    sources, = geo.readback(root, pins, alpha.OUT, prev.V329, ["SOURCES.csv"])
    edits, = geo.readback(root, pins, clocks.draft.OUT, clocks.V484, ["FRAMES.csv"])
    prior, = geo.readback(root, pins, prev.OUT, clocks.draft.hub.V482, ["FRAMES.csv"])
    keys, inventory = geo.keyed(sources, "identity"), []
    placed = [z for z in rows if z["default_draw"] == "True"]
    check(len(placed) == 51 and len(keys) == 35 and len(frames) == 3034 and len(edits) == 2588, "coverage")
    trace, overlaps, limits, usage, extra, highlights = [], [], [], set(), [], []
    counts = Counter(z["identity"] for z in placed)
    cache, required, signatures, held_out = {}, set(), {}, []
    for c in chapters:
        e, n, cutoff = c["event"], int(c["old"]), int(c["parent"])
        sites = [z for z in placed if z["event"] == e]
        ticks = [z for z in frames if z["event"] == e]
        check([int(z["local"]) for z in ticks] == list(range(max(n, cutoff))), "clock grid")
        for z in sites:
            identity = z["identity"]
            if identity in cache:
                continue
            src = keys[identity]
            rgb, weight = prev.decode(src)
            length = len(rgb)
            check(src["source"] == z["source"] and length == int(z["source_frames"]), "source")
            if z["role"] == "background":
                check(int(weight.min()) == 255 and rgb.shape[1:] == (232, 416, 3), "unbound lower plane")
            signatures[identity] = [sha(f.tobytes()) for f in rgb]
            cache[identity] = (np.ascontiguousarray(alpha.canvas(rgb)), alpha.canvas(weight))
            inventory.append(dict(identity=identity, name=src["source"], frames=length,
                                  distinct_rgb=len(set(signatures[identity])), alpha=src["raw_y_sha256"],
                                  raw=src["raw_sha256"]))
        old, pred = spans(sites, n, False), spans(sites, cutoff, True)
        scoped, hashes = [], []
        for t, tick in enumerate(ticks):
            k = pred[t] if t < cutoff else None
            if k is not None:
                required.update([k[0], *k[1]])
            if t < n:
                z = qframe(e, t, tick, old[t], k, prior[int(tick["prior"])], cache, overlaps)
                if z["draft"] != "":
                    check(edits[int(z["draft"])]["rgb"] == z["old_rgb"], "draft drift")
                    usage.update([old[t][0], *old[t][1]])
                    if k is not None:
                        scoped.append(z)
                if k is not None:
                    hashes.append(z["expected_rgb"])
                trace.append(z)
            else:
                hashes.append(sha(compare_layers(k, cache)[1]))
            if k is not None and tick["draft"] == "":
                held_out.append((e, t, hashes[-1]))
        check(len(hashes) == cutoff and len(scoped) == min(cutoff, int(c["draft"])), "shared range")
        changed = [z for z in scoped if z["changed_pixels"]]
        for reason, pred_fn in (("SOURCE", lambda z: z["ordinal_change"] == "True"),
                                ("EFFECT", lambda z: z["overlay_change"]),
                                ("PIXELS", lambda z: z["changed_pixels"] > 0)):
            flag = np.array([pred_fn(z) for z in scoped], dtype=bool)
            for a, b in prev.pg.screen.intervals(flag):
                limits.append(dict(event=e, reason=reason, first=a, end=b, draft=int(scoped[a]["draft"]),
                                   length=b-a, first_rgb=scoped[a]["expected_rgb"]))
        highlights.append(dict(event=e, compared=len(scoped),
            base=sum(z["changed_base"] for z in scoped), overlay=sum(z["overlay_change"] for z in scoped),
            pixels=len(changed), effect_only=sum(not z["changed_base"] for z in changed),
            peak_changed_pixels=max(z["changed_pixels"] for z in scoped),
            worst_mae=max(z["mae"] for z in scoped), unobserved_exit=True))
        for z in sites:
            name = z["identity"]
            counts[name] -= 1
            if not counts[name]:
                cache.pop(name)
    check(not cache and not any(counts.values()) and len(trace) == len(prior) == 2851 and
          len(inventory) == 35 and len(overlaps) == 108, "replay inventory")
    # Pixel aliases alone cannot justify removing an event, its spoken lines or its timing.
    kept_rgb = {z["rgb"] for z in edits}
    for e, t, digest in held_out:
        extra.append(dict(event=e, local=t, rgb=digest, also_in_draft=digest in kept_rgb))
    for z in inventory:
        sid = z["identity"]
        seen = {n for k, n in usage if k == sid}
        crossed = {n for k, n in required if k == sid}
        omitted = sorted(set(range(z["frames"]))-seen)
        z.update(used=len(seen), parent=len(crossed), required_not_in_draft=len(crossed-seen),
                 outside_parent=len(seen-crossed), omitted=len(omitted))
        if omitted:
            check((sid == "main:2484" and omitted == list(range(27))) or
                  (sid in ("main:2491", "main:2492") and omitted == list(range(60, 150))), "unexpected uncovered media")
    all_expected = {z["expected_rgb"] for z in trace if z["expected_rgb"]} | {z["rgb"] for z in extra}
    new = {z["rgb"] for z in extra if not z["also_in_draft"]}
    check(not required-usage and len(set(z["hidden_rgb"] for z in overlaps)) == 27 and
          len(extra) == 337 and len(new) == 4 and sum(z["compared"] for z in highlights) == 2270 and
          sum(z["pixels"] for z in highlights) == 384 and sum(z["base"] for z in highlights) == 141 and
          sum(z["overlay"] for z in highlights) == 259, "source accounting")
    summary = dict(physical=sum(z["frames"] for z in inventory), draft_positions=len(usage),
        parent_positions=len(required), only_in_parent=len(required-usage), only_in_draft=len(usage-required),
        shared=sum(z["compared"] for z in highlights), different=sum(z["pixels"] for z in highlights),
        changed_base=sum(z["base"] for z in highlights), changed_effect=sum(z["overlay"] for z in highlights),
        effect_only=sum(z["effect_only"] for z in highlights), occluded_positions=27,
        sensitive_overlap=sum(z["changed_pixels"] > 0 for z in overlaps), parent_not_in_draft=len(extra),
        parent_only_new_rgb=len(new), all_missing_rgb=len(all_expected-kept_rgb),
        old_only_rgb=len(kept_rgb-all_expected), parent_distinct_rgb=len(all_expected),
        draft_distinct_rgb=len(kept_rgb),
        human_approved=False, upload=False, render_allowed=False,
        scope="Conditional RGB and paired source ordinals, not live playback, audio equality or publication.")
    return fam.stages.policy.outputs(summary, pins, SOURCES=inventory, OVERLAP=overlaps, PIXELS=trace,
                                     RANGES=limits, CHAPTERS=highlights, PARENT_ONLY=extra)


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
