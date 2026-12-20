"""Account for every ac1101 frame outside the primary cut; never infer a device exit from a file."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from . import audit_ac1101_cut_reconciliation as prior
from .audit_final_media_history import check, sha

geo, fam, SPF = prior.geo, prior.fam, prior.SPF
OUT = "ac1101_extension_evidence_v491_20261216"
V489 = "E23332F4E1529D3440467DC777137260CA3580DA258690F4502CB136BBD75102"
OUTSIDE = "OUTSIDE_PARENT_KEEP_FOR_STUDY"


def measure(wave):
    pos = np.flatnonzero(np.any(wave != 0, axis=1))
    return dict(first=int(pos[0]) if len(pos) else None, end=int(pos[-1])+1 if len(pos) else None,
                nonzero=len(pos), peak=float(np.abs(wave).max(initial=0)))


def audio(root, pins, inputs, chapters, calls, frames, expected):
    path, = [Path(k) for k in inputs if "v316_" in k and k.endswith("PRODUCTION_VERIFICATION.json")]
    mix = geo.pinned(pins, path, inputs[str(path)])["mix"]
    check({(x["request"], x["disposition"]) for x in mix["excluded"]} == {("229", "EXCLUDE_BGM")},
          "bus exclusion drift")
    table = {(z["event"], z["request"]): z for z in calls}
    check(len(calls) == len(table) == len(mix["cues"]) == 49, "request count")
    journal, waves = [], {}
    master = np.zeros((len(frames)*SPF, 2), "<f4")
    active = [[] for _ in frames]
    for cue in mix["cues"]:
        event, request = cue["unit"], cue["request"]
        z = table.pop((event, request))
        digest, n = cue["sha256"], int(z["samples_kept"])
        check(z["bus"] == cue["bus"] and z["bus"] in ("SE", "VOICE") and
              0 <= n <= cue["samples"] <= cue["granule"] and
              mix["sources"][cue["source"]] == digest, "source identity")
        if digest not in waves:
            waves[digest] = prior.prev.ogg.exact(Path(cue["source"]), digest, cue["granule"])
            pins[cue["source"]] = digest
        src = waves[digest]
        check(sha(src) == z["pcm_sha256"] and not src[cue["samples"]:].any(), "source or EOS drift")
        ch = chapters[event]
        start = int(ch["out"])*SPF+cue["start_sample"]
        if n:
            check(start == int(z["kept_start"]) and start+n == int(z["kept_end"]) <= int(ch["out_end"])*SPF,
                  "detached cue")
            master[start:start+n] += src[:n]
        else:
            check(z["action"] == "ALIAS_FULL_VOICE", "missing cue")
        if z["mapped_event"] != event:
            dest, = [d for d in calls if d["event"] == z["mapped_event"] and d["request"] == request]
            check(dest["pcm_sha256"] == z["pcm_sha256"] and dest["kept_start"] == z["mapped_start"] and
                  not src[int(dest["samples_kept"]):].any(), "alias lost signal")
        else:
            check(not src[n:].any(), "lost active tail")
        boundary = int(ch["parent"])*SPF-cue["start_sample"]
        first = max(0, boundary)
        extent = measure(src[first:n])
        if n > first:
            journal.append(dict(event=event, request=request, bus=z["bus"], cut=int(ch["parent"]),
                                sample_from=first, sample_to=n, past=n-first, **extent,
                                sha256=digest, relative_to="start of excess segment"))
            for k in range((start+first)//SPF, (start+n+SPF-1)//SPF):
                a, b = max(first, k*SPF-start), min(n, (k+1)*SPF-start)
                check(frames[k]["event"] == event and frames[k]["basis"] == OUTSIDE and a < b, "bad stem extent")
                if src[a:b].any():
                    active[k].append((z["bus"], request))
    master *= mix["gain"]
    check(not table and sha(master) == expected and len(waves) == 37 and
          all(sha(s) == z["pcm"] for s, z in zip(master.reshape(-1, SPF, 2), frames, strict=True)), "PCM mismatch")
    return journal, active


def inspect_tick(row, prev, layers, pages, stems, info):
    k, t = int(row["out"]), int(row["local"])
    e = row["event"]
    check(row["basis"] == OUTSIDE and t >= int(info["parent"]) and
          prev["event"] == e and int(prev["local"])+1 == t, "not a continuous extension")
    secondary, legacy = [], []
    for z in layers:
        if z["default_draw"] != "True" or z["role"] != "screen_overlay":
            continue
        if z["event"] != z["scene"]:
            if any(a <= t < b for a, b, _ in json.loads(z["runs"])):
                secondary.append(z["identity"])
        elif int(z["first"]) <= t < int(z["end"]):
            legacy.append(z["identity"])
    sub = [v for v in pages if int(v["first"]) <= k < int(v["end"])]
    check(all(v["event"] == e for v in sub) and
          sha(repr(tuple((v["ja"], v["zh"]) for v in sub)).encode()) == row["text"], "page drift")
    held = t >= int(info["first_pass"])
    same = row["rgb"] == prev["rgb"]
    reason = []
    if stems:
        reason.append("STEM")
    if sub:
        reason.append("TEXT")
    if secondary:
        reason.append("SECONDARY")
    if legacy:
        reason.append("LEGACY_OVERLAY")
    if not held or not same:
        reason.append("PICTURE")
    return dict(event=e, local=t, out=k, held=held, same_as_previous=same, rgb=row["rgb"],
                se="|".join(s for bus, s in stems if bus == "SE"),
                voice="|".join(s for bus, s in stems if bus == "VOICE"),
                pages="|".join(x["source_page"] for x in sub), secondary="|".join(secondary),
                legacy_overlay="|".join(legacy), reason="|".join(reason) or "IDLE", actual_exit_known=False)


def classify(seq):
    # Never close up a silence within a sound or an animated layer. Keep one end guard.
    last = max((i for i, t in enumerate(seq) if t["reason"] != "IDLE"), default=-1)
    for i, t in enumerate(seq):
        if t["reason"] == "IDLE":
            t["reason"] = "INTERIOR_GAP" if i <= last else "GUARD" if i == last+1 else "REDUNDANT_SUFFIX"
    return Counter(t["reason"] for t in seq)


def build(root):
    pins = {}
    report, inputs, parts, frames, calls, pages, routes = geo.readback(root, pins, prior.OUT, V489,
        ["SUMMARY.json", "INPUTS.json", "CHAPTERS.csv", "FRAMES.csv", "CALLS.csv", "PAGES.csv", "ROUTES.csv"])
    cuts, layers = geo.readback(root, pins, prior.clocks.OUT, prior.sound.V485, ["CHAPTERS.csv", "LAYERS.csv"])
    effects, = geo.readback(root, pins, prior.sound.OUT, prior.V487, ["EFFECTS.csv"])
    check(not report["render_allowed"] and len(frames) == report["frames"] and
          all(int(z["out"]) == i for i, z in enumerate(frames)), "unexpected prior edit")
    chapters = geo.keyed(parts, "event")
    for x in cuts:
        chapters[x["event"]].update(parent=x["parent"], first_pass=x["first_pass"])
    check(len(chapters) == len(cuts) == 13 and len(routes) == 31 and
          {z["request"] for z in effects} == {"947", "1040"}, "event scope")
    for z in effects:
        check(z["stop_known"] == z["gain_known"] == z["start_observed_in_cat"] == z["add"] == "False" and
              int(z["local"])*SPF+int(z["samples"]) <= int(chapters[z["event"]]["parent"])*SPF,
              "reassess secondary sound")
    tails, live = audio(root, pins, inputs, chapters, calls, frames, report["pcm_sha256"])
    audit, by_event = [], []
    parent_rgb = {f["rgb"] for f in frames if f["basis"] != OUTSIDE}
    for e, item in chapters.items():
        first, end, stop = (int(item[k]) for k in ("out", "out_end", "parent"))
        check([int(z["local"]) for z in frames[first:end] if z["event"] == e] == list(range(end-first))
              and all((z["basis"] == OUTSIDE) == (i >= stop) for i, z in enumerate(frames[first:end])),
              "extension boundary")
        if first+stop >= end:
            continue
        ls = [z for z in layers if z["event"] == e]
        seq = [inspect_tick(frames[k], frames[k-1], ls, pages, live[k], item) for k in range(first+stop, end)]
        counts = classify(seq)
        rgb = {z["rgb"] for z in seq}
        by_event.append(dict(event=e, first=stop, end=end-first, ticks=len(seq),
            routes="|".join(z["route"] for z in routes if e in z["events"].split("|")),
            active_se=sum(bool(t["se"]) for t in seq), voice=sum(bool(t["voice"]) for t in seq),
            text=sum(bool(t["pages"]) for t in seq), secondary=sum(bool(t["secondary"]) for t in seq),
            legacy_overlay=sum(bool(t["legacy_overlay"]) for t in seq), held=sum(t["held"] for t in seq),
            rgb=len(rgb), outside_only_rgb=len(rgb-parent_rgb), interior=counts["INTERIOR_GAP"],
            guard=counts["GUARD"], redundant=counts["REDUNDANT_SUFFIX"]))
        audit.extend(seq)
    check(len(audit) == report["unresolved_extensions"] == 318 and len(by_event) == 7 and
          sum(z["held"] for z in audit) == 266 and {z["request"] for z in tails if z["nonzero"]} ==
          {"1035", "1036", "1044", "1049", "4330"}, "unexpected tail inventory")
    counts = Counter(z["reason"] for z in audit)
    totals = {k: sum(z[k] for z in by_event) for k in
              ("active_se", "voice", "text", "secondary", "legacy_overlay", "held", "interior", "guard", "redundant")}
    summary = dict(events=len(by_event), frames=len(audit), totals=totals, reasons=dict(counts),
                   missing_if_clipped=len({z["rgb"] for z in audit}-parent_rgb),
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Editorial extension evidence only; no exit, gain or event trigger inferred. No time removed.")
    return fam.stages.policy.outputs(summary, pins, EXTENSIONS=audit, CHAPTERS=by_event, TAILS=tails)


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
