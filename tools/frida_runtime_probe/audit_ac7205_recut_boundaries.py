"""Trace the held news edit's frozen tails and projected voice windows, without rendering."""
import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac7205_shared_dialogue as prior
from . import audit_native416_vorbis_origin as ogg
from .audit_final_media_history import check, sha

geo, history = prior.geo, prior.history
OUT = "native416_ac7205_recut_boundaries_v440_20261214"
V366 = "B8BCF821DB044233D179502B912942BDF5A1E3C301C081D18579F1342EAAB296"
SPF = prior.SAMPLES


def loop_keys(intro, cycle, count):
    """First pass, then the keyed suffix only; identical bytes do not cancel a layer."""
    check(intro and cycle and count >= len(intro), "missing loop or short base")
    return intro + [cycle[i % len(cycle)] for i in range(count-len(intro))]


def delta_means(y, start, end, refs):
    check(0 < start < end <= len(y) and len(refs) == end-start and
          all(0 <= j < start for j in refs), "invalid comparison window")
    frozen = y[start-1]
    actual = y[start:end].astype(np.int16)
    return (float(np.abs(actual-frozen).mean()), float(np.abs(actual-y[refs]).mean()))


def legacy_offsets(old, kept):
    # The retained order survives the recut, but decoded samples still use the old clock.
    check([e for e in old if e in kept] == list(kept), "missing or reordered chapter")
    return {e: old[e] for e in kept}


def pictures(root, pins, group, original, docs):
    cuts, hosts, layers = geo.ao.sec.tables(root, pins, "CUTS.csv", "HOSTS.csv", "LAYERS.csv")
    packs, bound = geo.pictures(root, pins)
    film, = [x for x in group["media"] if x["edition"] == "none"]
    y = np.frombuffer(geo.ao.media.decode(Path(film["path"])), "u1").reshape(3827, 232, 416)
    rows = []
    for e, c in original.items():
        if e == prior.INTRO:
            layer, = [x for x in layers if x["event"] == e]
            keys, = [x for x in hosts if x["event"] == e]
            cut, = [x for x in cuts if x["event"] == e]
            check((layer["identity"], layer["first"], layer["end"], cut["cut_frames"], keys["flags"]) ==
                  ("patch:1491", "0", "20", "100", "[0, 1, 1]"), "opening changed")
            flags = [x["flags"] for x in hosts if x["family"] == prior.news.FAMILY
                     and x["host"] == keys["host"] and x["event"] != e]
            check(flags == ["[0, 2, 0]"]*4, "opening mode differs")
            frames = prior.clips(docs[e], pins)
            check(len(frames) == c["end_frame_exclusive"]-c["start_frame"] == 77 and
                  len(set(frames)) == 20 and frames[19:] == [frames[19]]*58, "opening hold")
            continue
        seq = sorted([x for x in layers if x["event"] == e], key=lambda z: int(z["first"]))
        if any(x["identity"] in ("patch:1508", "patch:1509") for x in seq):
            continue  # color frame continuity needs separate evidence
        a, b = seq
        n, m = int(a["source_frames"]), int(b["source_frames"])
        host, = [x for x in hosts if x["event"] == e and x["host"] == a["host"]]
        cut, = [x for x in cuts if x["event"] == e]
        check(a["host"] == b["host"] and host["status"] == "STRUCTURAL_KEY" and
              (int(host["loop"]), int(host["frames"]), host["flags"]) == (n, n+m, "[0, 3, 1]") and
              [int(x[k]) for x in seq for k in ("first", "end")] == [0, n, n, n+m], "loop key drift")
        keys = []
        for x in seq:
            asset = bound[x["identity"]]
            check((asset["name"], asset["frames"]) == (x["source"], x["source_frames"]) and
                  (x["width"], x["height"]) == ("416", "232"), "source mismatch")
            _, mask, ids, _ = ogg.prior.effects.planes(packs, dict(asset, width=416, height=232),
                                                       asset["raw_sha256"])
            check(mask.min() == 255, "transparent body")
            keys.append(ids)
        same = bound[a["identity"]]["raw_sha256"] == bound[b["identity"]]["raw_sha256"]
        check((keys[0] == keys[1]) == same, "picture equivalence mismatch")
        start, end = c["start_frame"], c["end_frame_exclusive"]
        old = prior.clips(docs[e], pins)
        base = n if same else n + m
        check(len(old) == end-start and len(set(old)) == base and
              old[base:] == [old[base-1]]*(len(old)-base), "legacy hold mismatch")
        check([x["source_sha256"] for x in docs[e]["clips"]] ==
              [bound[x["identity"]]["mp4_sha256"] for x in seq[:1 if same else 2]], "chapter inputs")
        projected = loop_keys(*keys, len(old))
        replace = len(old)-base
        hold, cycle = None, None
        if replace:
            indices = [start+(0 if same else n)+i % m for i in range(replace)]
            hold, cycle = delta_means(y, start+base, end, indices)
            check(hold < .05 and cycle > hold+.1, "cannot distinguish old hold from playback")
        rows.append(dict(event=e, old_start=start, old_end=end, first_held=start+base, held=replace,
                         parent_cut=int(cut["cut_frames"]), first_pass=n+m, loop_start=n,
                         intro=a["identity"], repeat=b["identity"], byte_alias=same, key_sha256=host["sha256"],
                         old_hold_y_mad=hold, proposed_cycle_y_mad=cycle,
                         changed_source_keys=sum(k != projected[base-1] for k in projected[base:]),
                         proposed_pair_keys_sha256=sha(history.json_bytes(projected)),
                         device_verified=False))
    check([x["held"] for x in rows] == [40, 23, 10, 26, 13, 0] and
          sum(x["byte_alias"] for x in rows) == 2, "unexpected hold set")
    return rows, hosts


def clock(cue, source):
    check(cue["bus"] in ("VOICE", "SE") and
          (source["volume_bus"], source["strict_no_bgm_disposition"], source["path"],
           int(source["sound_id"]), source["start_ms"]) ==
          (cue["bus"], "RETAIN_VERIFIED_"+cue["bus"], cue["source"], cue["sound_id"], cue["original_ms"]),
          "source/bus mismatch")
    if cue["bus"] == "VOICE":
        check(cue["basis"] == "parent_frame" and cue["start_sample"] in (SPF, 21*SPF), "voice onset")
    else:
        check(cue["basis"] == "event_ms" and cue["start_sample"] == cue["original_ms"]*48, "effect onset")


def audio(pins, mix, chapters, docs):
    sounds, tracks = {}, []
    for q in mix["cues"]:
        e, key = q["unit"], q["request"]
        src, = [x for x in docs[e]["audio"] if x["request_id"] == key]
        clock(q, src)
        file = Path(q["source"])
        digest = history.link(pins, file, q["sha256"])
        if digest not in sounds:
            sounds[digest] = ogg.exact(file, digest, q["granule"])
        wave = sounds[digest]
        check(len(wave) == q["granule"] and 0 < q["samples"] <= len(wave), "length conflict")
        peak = float(np.abs(wave[q["samples"]:]).max(initial=0))
        check(peak < .0001, "legacy missing audible ending")
        start = chapters[e]["start_frame"]*SPF+q["start_sample"] if e in chapters else None
        if start is not None:
            check(start+q["samples"] <= chapters[e]["end_frame_exclusive"]*SPF, "overrun")
        tracks.append(dict(event=e, request=key, bus=q["bus"], sha256=digest, pcm_sha256=sha(wave),
                           old_sample=q["destination_sample"], proposed_sample=start, old_length=q["samples"],
                           total_samples=len(wave), excess=len(wave)-q["samples"], excess_peak=peak,
                           represented_by_full_source=start is not None and len(wave) == q["samples"]))
    retained = [x for x in tracks if x["proposed_sample"] is not None]

    def identities(items):
        return {(x["bus"], x["request"], x["sha256"]) for x in items}

    check(len(tracks) == 41 and len(sounds) == 17 and identities(tracks) == identities(retained)
          and Counter(x["bus"] for x in retained) == {"SE": 23, "VOICE": 5} and
          [x["excess"] for x in tracks if x["excess"]] == [1, 1, 27], "sound coverage")
    check(len(mix["excluded"]) == 3 and all((x["request"], x["bus"], x["disposition"]) ==
          ("226", "BGM", "EXCLUDE_BGM") for x in mix["excluded"]), "no-BGM boundary")
    return tracks


def windows(report, captions, hosts, tracks, old, chapters):
    rows = []
    for x in report["captions"]["page_windows"]:
        e = x["event"]
        if e not in chapters:
            continue
        q, = [t for t in tracks if t["event"] == e and t["bus"] == "VOICE"]
        key, = [t for t in hosts if t["event"] == e and t["host"] == x["host"]]
        first, last = json.loads(key["fields"])[:2]
        base = chapters[e]["start_frame"]
        start = base+first
        end = max(base+last+1, (q["proposed_sample"]+q["total_samples"]+SPF-1)//SPF)
        check(key["status"] == "STRUCTURAL_KEY" and x["requests"] == q["request"] and
              x["start"] == old[e]["start_frame"]+first and start*SPF == q["proposed_sample"] and
              (not rows or start >= rows[-1]["end"]) and start < end <= chapters[e]["end_frame_exclusive"],
              "caption timing conflict")
        rows.append(dict(event=e, request=x["requests"], start=start, end=end,
                         parent_key_end=base+last+1, old_start=x["start"], old_end=x["end"],
                         ja_sha256=captions[e, "ja"], zh_sha256=captions[e, "zh"]))
    check(len(rows) == len({x["request"] for x in rows}) == 5, "not five voices")
    return rows


def build(root):
    pins = {}
    pairs, se, coverage, summary = geo.readback(root, pins, prior.OUT, V366,
                                                 ["PAIRS.csv", "EFFECTS.csv", "COVERAGE.csv", "SUMMARY.json"])
    paths, = geo.readback(root, pins, prior.news.OUT, prior.V365, ["ROUTES.csv"])
    group, report, mix = geo.prior_edits(root, pins)[1][prior.news.FAMILY]
    old = geo.keyed(mix["chapters"], "event")
    docs = {Path(p).stem: geo.pinned(pins, Path(p), h) for p, h in mix["sources"].items()
            if Path(p).parent.name == "events"}
    check(set(old) == set(docs) and len(old) == 21 and all(docs[e]["event"] == e for e in old),
          "missing legacy chapter")
    omit = {x["prefixed"]: x["direct"] for x in pairs}
    routes = prior.mapping(paths, list(old), omit)
    check(history.csv_bytes(routes) == history.csv_bytes(coverage) and len(routes) == 98, "route projection")
    offsets = [row for a, b in omit.items() for row in prior.compare_se(mix["cues"], a, b, 20*SPF)]
    check(history.csv_bytes(offsets) == history.csv_bytes(se), "untracked SE difference")
    cursor, kept = 0, {}
    for e, c in old.items():
        if e not in omit:
            length = c["end_frame_exclusive"]-c["start_frame"]
            kept[e] = dict(event=e, start_frame=cursor, end_frame_exclusive=cursor+length)
            cursor += length
    check(cursor == summary["projected_frames_only"] and list(kept) == summary["proposed_visual_units"],
          "different projection")
    tails, hosts = pictures(root, pins, group, legacy_offsets(old, kept), docs)
    tracks = audio(pins, mix, kept, docs)
    captions = prior.subtitles(Path(group["media"][0]["path"]).parent, report, pins)
    pages = windows(report, captions, hosts, tracks, old, kept)
    counts = dict(family=prior.news.FAMILY, status="HOLD", old_frames=3827, projected_frames=cursor,
                  projected_chapters=len(kept), visual_rows=len(routes), frozen_body_frames=sum(t["held"] for t in tails),
                  changed_if_cycled=sum(t["changed_source_keys"] for t in tails), opening_frozen_separate=57,
                  source_alias_hold_frames=sum(t["held"] for t in tails if t["byte_alias"]),
                  effect_deltas=len(offsets), distinct_audio_sources=len({x["sha256"] for x in tracks}),
                  projected_cues=sum(t["proposed_sample"] is not None for t in tracks), captions=len(pages),
                  approved=False, changed_media=False, upload=False, device_verified=False,
                  unresolved=["007 is a different mode from the four 20-frame introductions",
                              "blue/red border phase and frame 0; lifetime of layers at cuts",
                              "editorial timings only; preserve alternate SE timings in EFFECTS.csv"])
    return prior.policy.outputs(counts, pins, CHAPTERS=list(kept.values()), TAILS=tails, AUDIO=tracks,
                                PAGES=pages, EFFECTS=offsets, ROUTES=routes)


def run(root, mode):
    out, target = build(root), root/OUT
    if mode == "save" and not target.exists():
        with TemporaryDirectory(dir=root, prefix="news_check_") as td:
            stage = Path(td)/OUT
            stage.mkdir()
            history.save(stage, out)
            stage.rename(target)
    if mode != "preflight":
        check(target.resolve(strict=True) == target and set(target.iterdir()) == {target/k for k in out} and
              all(not (target/k).is_symlink() and (target/k).read_bytes() == b for k, b in out.items()),
              "audit differs")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
