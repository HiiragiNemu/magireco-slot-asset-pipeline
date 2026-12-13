"""Check which revival transitions the old recordings actually sampled.

Use only a late, effect-free model for alignment. Hold out the first 56 frames
when comparing a cold start to continuous playback from the preceding cut.
"""
import argparse
from pathlib import Path
import subprocess

import numpy as np

from . import audit_ac1103_device_comparison as device
from . import audit_native416_resume_gates as gates
from .audit_final_media_history import check, sha

dual, geo, history = device.dual, gates.geo, gates.history
OUT = "native416_ac1103_resume_control_v363_20261213"
V362 = "890EA6CEF384AFAFB85D0EB2736FAC5A4B8034A49A194B62E1DF32608ACE8854"
V354 = "A72C747EE24E3DD44249FCF0D8DFCEBAD2036055A8EAE1C39671FF2DBB2844C8"
SEQ = "5AE47053A722BEB245B068D500E1167398C9112D12952A7A33E0EEAAE9ADD6F2"


def context(sequence, entries, events, route):
    check(route["row"] == "30" and route["events"] == "ac1103_012|ac1103_013", "changed revival path")
    starts, calls = [[x for x in entries if x.get("kind") == kind]
                     for kind in ("forced_event_context_started", "scene_request_executed")]
    check(len(starts) == len(calls) == len(sequence) == 2, "incomplete captured sequence")
    rows = []
    for i, (item, start, call) in enumerate(zip(sequence, starts, calls, strict=True), 1):
        e = item["label"]
        ev, = [x for x in events if x["event"] == e]
        q = call["request"]
        check(start["forced_event_label"] == call["forced_event_label"] == e == q["label"]
              and item["code"] == ev["code"] == q["code_hex"] == start["forced_event_code"] == call["forced_event_code"]
              and i == q["id"] == start["forced_event_request_id"] == call["forced_event_request_id"]
              and q["queued_unix_ms"] <= start["unix_ms"] <= call["unix_ms"]
              and call["unix_ms"]-start["unix_ms"] == call["forced_event_relative_ms"], "mixed capture")
        sites = [x["filename"] for x in entries if x.get("kind") == "forced_direction_load_resource"
                 and x["forced_event_label"] == e and x["filename"].endswith(".z2d")]
        rows.append(dict(ordinal=i, event=e, code=item["code"], time=call["unix_ms"],
                         effect_loads=sites.count(gates.HOST+".z2d"), sites=sites))
    check([x["event"] for x in rows] == ["ac1103_011", "ac1103_013"] and
          [x["effect_loads"] for x in rows] == [0, 1] and rows[0]["time"] < rows[1]["time"]
          and not any(x.get("forced_event_label") == "ac1103_012" for x in entries),
          "not a detached control")
    return dict(observed=rows, required=route["events"], sampled_handoff=False,
                issue="011 has no matching effect load; 012 was not requested")


def luma(rgb):
    n = len(rgb)
    check(rgb.dtype == np.uint8 and rgb.shape == (n, 232, 416, 3), "wrong frame format")
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "rawvideo",
        "-s", "416x232", "-pix_fmt", "rgb24", "-i", "pipe:0", "-vf", "scale=104:58:flags=area",
        "-pix_fmt", "gray", "-f", "rawvideo", "-"], input=rgb.tobytes())
    return np.frombuffer(raw, "u1").reshape(n, 58, 104)


def inputs(event, table, sources, catalog, bundles, bound, chapter, predictions):
    rows = [x for x in table if x["event"] == event]
    n = int(chapter["frames"])
    cache = {}

    def fetch(x):
        identity = x["identity"]
        if identity not in cache:
            data, rgb, alpha = geo.ao.decode_picture(catalog[x["name"]], bundles, bound)
            check(identity == data["identity"] and data["source"] == x["name"] and all(
                str(data[k]) == sources[identity][k] for k in ("raw_sha256", "raw_y_sha256", "width", "height", "frames")),
                "wrong raw color or alpha")
            cache[identity] = dual.duo.canvas(rgb), dual.duo.canvas(alpha)
        return cache[identity]

    old = dict(chapter)
    film = np.empty((n, 232, 416, 3), dtype="u1")
    dual.draw(film, old, rows, fetch, [])
    check(old["rgb_sha256"] == chapter["rgb_sha256"], "different v352 model")
    base = np.empty_like(film)
    dual.draw(base, {}, [x for x in rows if x["host"] != gates.HOST], fetch, [])
    rgb, alpha = [np.concatenate([a, b]) for a, b in zip(cache["patch:1811"], cache["patch:1812"], strict=True)]
    stop, = {int(x["host_first"]) for x in rows if x["slot"] == "8"}
    check(stop == {device.WIN: 209, device.REVIVE: 377}[event], "wrong pre-logo interval")

    def test(label):
        ids = np.array([int(x[label]) for x in predictions[:stop]])
        return dual.duo.source_over(base[:stop], rgb[ids], alpha[ids])

    check(np.array_equal(film[:stop], test("detached")), "detached model drift")
    return luma(film[:stop]), luma(test("uninterrupted")), luma(base[:stop])


def locate(ticks, bare):
    peaks = bare.argmax(1)
    gap = np.array([row[j]-max(row[:max(0, j-4)].max(initial=-1), row[j+5:].max(initial=-1))
                    for j, row in zip(peaks, bare, strict=True)])
    use = (peaks >= 60) & (peaks < bare.shape[1]-5) & (bare.max(1) > .87) & (gap > .02)
    check(use.sum() >= 100 and len(set(peaks[use])) >= 40 and np.ptp(peaks[use]) >= 80,
          "weak late anchors")
    offsets = ticks[use]/90000-peaks[use]/30
    intercept = np.median(offsets)
    p95 = np.quantile(abs(offsets-intercept), .95)
    pred = np.rint((ticks/90000-intercept)*30).astype(int)
    check(p95 < .075 and pred[use].min() >= 56, "uncertain or overlapping windows")
    return pred, dict(first_index=int(np.flatnonzero(use)[0]), points=int(use.sum()),
                      unique_frames=len(set(peaks[use])), start_ms=round(float(intercept)*1000, 3),
                      p95_ms=round(float(p95)*1000, 3))


def discriminate(scores, predictions, fit, event):
    rows = []
    for a, b in ((4, 16), (16, 56)):
        chosen = np.flatnonzero((predictions >= a) & (predictions < b))
        check(len(chosen) >= b-a and chosen[-1] < fit["first_index"], "missing held-out frames")
        options = predictions[chosen, None]+np.arange(-4, 5)
        x, y, z = [s[chosen[:, None], options].max(1) for s in scores]
        check(np.isfinite([x, y, z]).all() and np.median(x) > .90 and (x > y).all()
              and np.median(x-y) > (.3 if a == 4 else .002) and np.median(x-z) > .05,
              "images do not distinguish detached effect")
        rows.append(dict(event=event, first=a, exclusive=b, points=len(chosen), capture_first=int(chosen[0]),
                         capture_last=int(chosen[-1]), cold=round(float(np.median(x)), 6),
                         carried=round(float(np.median(y)), 6), no_effect=round(float(np.median(z)), 6),
                         median_paired_advantage=round(float(np.median(x-y)), 6),
                         minimum_paired_advantage=round(float((x-y).min()), 6)))
    return rows


def audit(root):
    pins = {}
    chapters, routes = geo.readback(root, pins, dual.OUT, device.lookup.V352, ["CHAPTERS.csv", "ROUTES.csv"])
    old, = geo.readback(root, pins, device.OUT, V354, ["SUMMARY.json"])
    predictions, = geo.readback(root, pins, gates.OUT, V362, ["PREDICTIONS.csv"])
    table, sources = geo.readback(root, pins, geo.OUT, dual.GEOMETRY, ["PLACEMENTS.csv", "SOURCES.csv"])
    events, = geo.ao.sec.tables(root, pins, "EVENTS.csv")
    data = root/device.lookup.CAPTURE
    summary = geo.pinned(pins, data/(data.name+"__summary.json"), device.SUMMARY)
    seq = data.parent.parent/"sequences/ac1103_011_to_013.json"
    check(Path(summary["sequence_json"]).parts[-3:] == seq.parts[-3:], "wrong archived sequence")
    sequence = geo.pinned(pins, seq, SEQ)
    catalog = geo.keyed(geo.pinned(pins, root/"native416_static_source_universe_v219r5_20260824"/
                        "ALL_COMPILED_CRI_MEDIA_PROBES.csv", geo.sc.CATALOG), "official_name")
    bundles, bound = geo.pictures(root, pins)
    windows, fits = [], {}
    for event in (device.REVIVE, device.WIN):
        chapter, = [x for x in chapters if x["event"] == event]
        entries, ticks, capture = device.capture_pair(root, pins, event)
        check(sha(ticks) == old["anchors"][event]["ticks"] and sha(capture) == old["anchors"][event]["luma"],
              "old capture drift")
        if event == device.REVIVE:
            info = context(sequence, entries, events, routes[-1])
        trials = inputs(event, table, geo.keyed(sources, "identity"), catalog, bundles, bound,
                        chapter, predictions)
        screen = device.norm(capture)
        scores = [screen@device.norm(x).T for x in trials]
        pred, fit = locate(ticks, scores[-1])
        fits[event] = dict(**fit, model_sha256=[sha(x) for x in trials])
        windows.extend(discriminate(scores, pred, fit, event))
    result = dict(status="DETACHED_CONTROL_ONLY", capture_samples=sum(x["points"] for x in windows),
                  supports="cold introduction in the two recorded contexts", paired_route_observed=False,
                  exact_player_phase=False, observed_audio=False, new_capture=False, changed_media=False,
                  release_changed=False, approved=False)
    proof = {"SUMMARY.json": history.json_bytes(result), "REQUESTS.json": history.json_bytes(info),
             "ALIGNMENT.json": history.json_bytes(fits), "SCORES.csv": history.csv_bytes(windows),
             "INPUTS.json": history.json_bytes(pins)}
    proof["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(proof.items())).encode()
    return proof


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    result = audit(args.root)
    if args.save:
        folder = args.root/OUT
        folder.mkdir(exist_ok=True)
        history.save(folder, result)
    print(result["SUMMARY.json"].decode(), sha(result["SHA256SUMS.txt"]))
