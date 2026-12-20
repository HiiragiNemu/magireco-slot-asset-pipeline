"""Separate news base timing from border compositing in the delivered, held files."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np

from . import audit_native416_news_hold_scope as hold
from . import composition_contract as contract
from .audit_final_media_history import check, sha

geo, fam, clocks, bounds = hold.geo, hold.fam, hold.clocks, hold.bounds
legacy = bounds.prior.old
OUT = "native416_news_border_residual_v588_20261216"
V574 = "22F84BAC7E4343F560EBE091B16C647587B5386E99EA1E0255F989716401E104"
ENTRY = {"ac7205_001": "ac7205_006", "ac7205_002": "ac7205_022"}
TARGET = set(ENTRY) | set(ENTRY.values())


def interior(mask, width, radius=2):
    """Keep only full square neighbourhoods. Never wrap across edges or rows."""
    check(mask.dtype == bool and mask.ndim == 1 and radius >= 0 and
          0 < width <= len(mask) and len(mask) % width == 0, "invalid interior")
    side = 2*radius+1
    padded = np.pad(mask.reshape(-1, width), radius)
    return np.lib.stride_tricks.sliding_window_view(padded, (side, side)).all((2, 3)).ravel()


def upper_residual(actual, envelope):
    check(actual.ndim == 2 and envelope.shape == (actual.shape[1],) and
          actual.dtype == envelope.dtype == np.uint8 and actual.size, "invalid comparison")
    d = actual.astype(np.int16)-envelope
    return (d > 16).sum(1), (d > 32).sum(1)


def layers(root, pins):
    summary, masks = geo.readback(root, pins, bounds.OUT, hold.phase.V567, ["SUMMARY.json", "MASKS.csv"])
    tables, trace = geo.readback(root, pins, bounds.prior.OUT, bounds.V566, ["SOURCES.csv", "TRACE.csv"])
    data = geo.keyed(tables, "identity")
    expected = geo.keyed(masks, "identity")
    packs, db = geo.pictures(root, pins)
    clear, solid = [np.ones(bounds.AREA, bool) for _ in range(2)]
    borders, backgrounds = {}, {}
    for key in sorted(bounds.prior.FRAME | {z["held_source"] for z in trace if z["event"] in TARGET}):
        src = data[key]
        check(src["name"] == db[key]["name"] and db[key]["mp4_sha256"] == src["color_file_sha"],
              "source mismatch")
        color, alpha, _, info = bounds.prior.channels.planes(packs, src, src["sha256"])
        check(info["sha_pairs"] == src["sha_pairs"] and not info["ignored_sfa_packets"], "channel hash")
        y = color[:, :bounds.AREA]
        if key in bounds.prior.FRAME:
            a, b = bounds.masks(alpha)
            clear &= a
            solid &= b
            check(contract.LEGACY_SCREEN_INPUTS[src["color_file_sha"]] == src["name"], "render gate missing")
            borders[key] = y
        else:
            check(info["alpha_min"] == 255, "unexpected background opacity")
            backgrounds[key] = y
    check((sha(clear), sha(solid)) == (summary["clear_sha256"], summary["opaque_sha256"]) and
          not (solid & clear).any(), "registration drift")
    for group, mask in ((borders, solid), (backgrounds, clear)):
        for k, y in group.items():
            ordered = "".join(sha(channel[mask]) for channel in y).encode("ascii")
            check(sha(ordered) == expected[k]["ordered_sha256"], "plane order")
    safe, pure = interior(solid, 416), interior(clear, 416)
    return trace, safe, pure, {k: v[:, safe].max(0) for k, v in borders.items()}, {
        k: np.ascontiguousarray(v[:, pure]) for k, v in backgrounds.items()}


def phases(root, pins, trace, bg):
    hosts, plane = geo.readback(root, pins, *clocks.V320, ["HOSTS.csv", "LAYERS.csv"])
    geom, = geo.readback(root, pins, geo.OUT, legacy.V351, ["PLACEMENTS.csv"])
    chapters, held = geo.readback(root, pins, hold.OUT, V574, ["CHAPTERS.csv", "HOLDS.csv"])
    prior = {(x["event"], int(x["local"])): x for x in held}
    samples = {}
    diagnostics = []
    for z in chapters:
        e = z["event"]
        if e not in TARGET:
            continue
        n = int(z["frames"])
        rows = [x for x in trace if x["event"] == e]
        source = [x for x in geom if x["event"] == e]
        check(len(rows) == n and len(source) == 3 and all(
            t["external"] == "null_in" and t["slot"] == "5" and t["cut"] == "100" and
            t["rectangle"] == "[0, 0, 1024, 576]" and t["renderer_state"] == "1" for t in source),
            "unresolved transform")
        base = [x for x in plane if x["event"] == e and x["identity"] in bg]
        host, = [x for x in hosts if x["event"] == e and x["host"] in {t["host"] for t in base}]
        border, = [x for x in plane if x["event"] == e and x["identity"] == rows[0]["border"]]
        start = int(z["start"])
        check(start == int(e in ENTRY) and int(border["first"]) == start and
              border["blend"] == "0" and border["opacity"] == "1.0", "independent border clock drift")
        track = hold.schedules(host, base, bg)
        check((track[0], track[1], track[2]) == (start, 3, 28 if e in ENTRY else 55),
              "unexpected motion mode")
        ticks = []
        first = int(rows[0]["prior_frame"])
        for i, t in enumerate(rows):
            check(int(t["frame"]) == i and int(t["prior_frame"]) == first+i and
                  t["border"] == border["identity"], "old position drift")
            tick = hold.tick(track, i)
            check((tick is None) == (i < start), "invalid start")
            if tick is None:
                continue
            key, ordinal, predicted, state = tick
            old = bg[t["held_source"]][int(t["held_at"])]
            changed = not np.array_equal(old, predicted)
            if (e, i) in prior:
                ref = prior[e, i]
                if i < 100:
                    check((key, ordinal) == (ref["request"], int(ref["ordinal"])), "parent drift")
                else:
                    check(ref["classification"] == "OUTSIDE_PARENT", "unverified exit")
            cls = ("KEY" if state == "PASS" else "REPEAT") if i < 100 else "BEYOND_TRIAL"
            ticks.append((i, cls, old, predicted, changed))
            diagnostics.append(dict(event=e, local=i, old=first+i, state=cls, prior_key=t["held_source"],
                                    prior_index=t["held_at"], predicted=key, predicted_index=ordinal,
                                    changed_on_clear=changed, selection=False))
        samples[e] = ticks
    check(samples.keys() == TARGET, "lost handoff")
    return samples, diagnostics


def measured_ticks(observed, ticks):
    for i, cls, old, predicted, changed in ticks:
        if changed:
            frame = observed[i].astype(np.int16)
            yield cls, int(np.abs(frame-old).sum()), int(np.abs(frame-predicted).sum())


def build(root):
    pins = {}
    trace, solid, clear, bounds_by_id, bg = layers(root, pins)
    trials, index = phases(root, pins, trace, bg)
    files, = geo.readback(root, pins, hold.OUT, V574, ["FILES.csv"])
    slots = geo.keyed(files, "edition")
    check(set(slots) == {"none", "ja", "zh"}, "unexpected versions")
    markers, = geo.readback(root, pins, legacy.OUT, bounds.prior.V565, ["CHAPTERS.csv"])
    documents, = geo.readback(root, pins, legacy.OUT, bounds.prior.V565, ["INPUTS.json"])
    claims = {}
    for x in markers:
        e = x["event"]
        path = root/legacy.cadence.OLD["ac7205"]/"_event_clean_visuals"/e/"render_manifest.json"
        doc = geo.pinned(pins, path, documents[str(path)])["source_composition_contract"]
        overlay, = [z for z in doc["composition_plan"]["clips"] if "overlay" in z["role"]]
        check(overlay["role"] == "loop_screen_overlay" and overlay["blend_mode"] == "screen" and
              overlay["start_ms"] == 0 and doc["event"] == e, "historical filter differs")
        try:
            contract.reject_legacy_screen_inputs(doc)
        except RuntimeError as err:
            check("HOLD_LEGACY_SCREEN" in str(err), "different failure")
        else:
            raise ValueError("unprotected screen input")
        a, n = int(x["start"]), int(x["frames"])
        check(a == sum(t[1] for t in claims.values()) and e not in claims and all(
            z["event"] == e and z["border"] == x["overlay"] for z in trace[a:a+n]), "edit drift")
        claims[e] = (a, n, x)
    check(len(claims) == 10 and sum(n for a, n, x in claims.values()) == 2212, "edition length")
    residuals, targets = [], []
    for edition, file in slots.items():
        path = Path(file["path"])
        geo.history.link(pins, path, file["sha256"])
        check(file["hold"] == "True" and file["upload"] == "False" and file["frames"] == "3827" and
              path.samefile(file["delivery"]), "not the same held file")
        movie = legacy.cadence.frames(legacy.cadence.media.decode(path, fmt="yuv420p"), 3827)
        for e, (a, n, x) in claims.items():
            frames = movie[a:a+n]
            digest = sha(frames)
            if edition == "none":
                check(digest == x["delivered_yuv"], "unexpected held video")
            y = frames[:, :bounds.AREA]
            low, high = upper_residual(y[:, solid], bounds_by_id[x["overlay"]])
            residuals.append(dict(edition=edition, event=e, start=a, frames=n, sha256=digest, border=x["overlay"],
                                  minimum_gt16=int(low.min()), minimum_gt32=int(high.min()),
                                  frames_gt16=int((low > 0).sum()), frames_gt32=int((high > 0).sum()),
                                  mean_gt32=float(high.mean()), peak_gt32=int(high.max()), hold=True))
            if e not in trials:
                continue
            metrics = defaultdict(list)
            for phase, observed, alternative in measured_ticks(y[:, clear], trials[e]):
                metrics[phase].append((observed, alternative))
            for phase, values in metrics.items():
                actual, alt = np.asarray(values).T
                targets.append(dict(edition=edition, event=e, phase=phase, changed=len(values),
                                    closer_to_held=int((actual < alt).sum()), ties=int((actual == alt).sum()),
                                    held_mae=float(actual.mean()/clear.sum()),
                                    alternative_mae=float(alt.mean()/clear.sum()), native_selected=False))
        del frames, y, movie
    check(len(residuals) == 30 and sum(z["frames"] for z in residuals) == 6636 and
          len(targets) == 24, "coverage")
    summary = dict(group=1, files=3, sections=10, old_frames=2212, first_key_absent=2,
                   opaque_interior=int(solid.sum()), transparent_interior=int(clear.sum()),
                   compared=sum(z["changed"] for z in targets),
                   closer_to_held=sum(z["closer_to_held"] for z in targets),
                   gt16=sum(z["frames_gt16"] for z in residuals), gt32=sum(z["frames_gt32"] for z in residuals),
                   tested_screen_guards=len(claims), render_allowed=False, human_approved=False, upload=False,
                   still_held=True, media_changed=False,
                   scope="Delivered luma versus raw, aligned opaque envelope and clear-region alternatives. "
                         "Not a renderer calibration, native phase selection or an output media comparison.")
    return fam.stages.policy.outputs(summary, pins, SCREENS=residuals, BASES=targets, TICKS=index)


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
