"""Reconcile news background holds on both edits, not the unresolved overlay or the player's delivery."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np

from . import audit_native416_branch_media_units as units
from . import audit_native416_news_caption_trials as captions
from . import audit_native416_news_phase_controls as phase
from .audit_final_media_history import check, sha

geo, fam, stages, clocks = phase.geo, phase.fam, phase.stages, phase.clocks
bounds, mix, SPF = phase.bounds, captions.mix, captions.SPF
OUT = "native416_news_hold_scope_v574_20261216"
V572 = "69968EBF958DB056096565229106E03009AB2097D22A93AE0DBDFAC8DCDEAE0A"
V573 = "C74C2C8F82888839206D809034BC8A0378FF73D92DE8839EBA03A2EB29CAD219"


def schedules(host, rows, keys):
    """Return one independent base track. Never give an absent first tick a fabricated image."""
    n, start, loop = [int(host[k]) for k in ("frames", "start", "loop")]
    fields, flags = json.loads(host["fields"]), json.loads(host["flags"])
    check(host["status"] == "STRUCTURAL_KEY" and start >= 0 and n > loop >= 0 and
          fields == [start, start+n-1]*3+[-1] and flags in ([0, 3, 1], [0, 1, 1], [0, 2, 0]) and
          (flags[1] == 3) == (loop > 0), "unbounded key")
    cells = []
    for z in sorted(rows, key=lambda x: int(x["first"])):
        k = z["identity"]
        check(z["event"] == host["event"] and z["host"] == host["host"] and k not in bounds.prior.FRAME
              and int(z["first"]) == start+len(cells) and int(z["end"])-int(z["first"]) == len(keys[k]),
              "placement gap or wrong layer")
        cells.extend((k, i, v) for i, v in enumerate(keys[k]))
    check(len(cells) == n and len(rows) == int(host["layers"]), "non-covering scene")
    return start, flags[1], loop, cells


def tick(track, i):
    start, mode, loop, cells = track
    if mode == 2 and i >= start+len(cells):
        return None  # finite key: unlike 007 its enable bit is off
    t = units.player.loops.scene_frame_at(event_frame=i, key_start_frame=start, scene_start_frame=0,
                                         scene_end_frame_inclusive=len(cells)-1, scene_loop_frame=loop,
                                         motion_mode=mode)
    if t is None:
        return None
    if mode == 1:
        state = "HOLD" if i-start >= len(cells) else "PASS"
    else:
        state = "REPEAT" if i-start >= len(cells) else "PASS"
    return (*cells[t], state)


def sample(tracks, i):
    hits = [v for track in tracks if (v := tick(track, i)) is not None]
    check(len(hits) == 1, "ambiguous or missing base")
    return hits[0]


def classify(i, cut, start, held, aligned, changed, state):
    check(0 <= i and start in (0, 1) and cut > start, "invalid clock")
    if i < start:
        return "NO_BASE_KEY"
    if i >= cut:
        return "OUTSIDE_PARENT"
    if not changed:
        return "SAME"
    if not aligned:
        return "ENTRY_OFFSET"
    if held and state == "PASS":
        return "SKIPPED_INTERVAL"
    check(held and state == "REPEAT", "unexplained conflict")
    return "SKIPPED_REPEAT"


def rebuild(root, pins):
    files, _, master = mix.plan.sound.binding(root, pins)
    parts, calls, archive = geo.readback(root, pins, mix.plan.OUT, mix.V570,
                                         ["MAP.csv", "TRACKS.csv", "FILES.csv"])
    prior, = geo.readback(root, pins, mix.OUT, captions.V571, ["SUMMARY.json"])
    pcm, bank, _ = clocks.audio.fifo.sound_bank(root, pins)
    raw, _ = mix.held.replay(master, pins, pcm, bank, "1")
    plan, _ = mix.primary([q for q in parts if q["role"] == "KEEP"],
                          [q for q in calls if q["emit"] == "True"], raw, master["gain"], pcm)
    check(files == archive and len(raw) == 3827*SPF and len(plan) == 3125*SPF and sha(plan) == prior["pcm"],
          "unrelated audio")
    return parts, calls, raw, files


def build(root):
    pins = {}
    parts, calls, raw, files = rebuild(root, pins)
    hosts, layers = geo.readback(root, pins, *clocks.V320, ["HOSTS.csv", "LAYERS.csv"])
    hist, = geo.readback(root, pins, units.player.OUT, units.V349, ["LAYERS.csv"])
    tails, = geo.readback(root, pins, *clocks.V440, ["TAILS.csv"])
    census, chapters, trace = geo.readback(root, pins, bounds.prior.OUT, bounds.V566,
                                          ["INPUT_KEYS.csv", "CHAPTERS.csv", "TRACE.csv"])
    windows, = geo.readback(root, pins, captions.OUT, V572, ["WINDOWS.csv"])
    before, = geo.readback(root, pins, phase.OUT, V573, ["ENTRIES.csv"])
    keys, edits, positions = defaultdict(list), defaultdict(list), defaultdict(list)
    for z in census:
        k = z["identity"]
        check(int(z["index"]) == len(keys[k]), "missing ordinal")
        keys[k].append(z["yuv_sha256"]+z["alpha_sha256"])
    for z in parts:
        edits[z["original"]].append(z)
    for i, z in enumerate(trace):
        e = z["event"]
        check(int(z["prior_frame"]) == i and int(z["frame"]) == len(positions[e]), "unbound frame")
        positions[e].append(z)
    check(list(positions) == list(edits) == [z["event"] for z in chapters] and len(positions) == 21,
          "chapter scope")
    index = geo.keyed(tails, "event")
    work, details, proof = [], [], {}
    metrics = 'holds no_key entry_offset legacy_skip same different beyond voice_frames page_frames nonzero shift_free_changes'.split()
    for c in chapters:
        e, size, pad = c["event"], int(c["frames"]), int(c["pad"])
        keep = c["projected"] == "True"
        counts = positions[e]
        first = size-pad
        planes = [z for z in layers if z["event"] == e and z["identity"] not in bounds.prior.FRAME]
        parents = [h for h in hosts if h["event"] == e and h["host"] in {z["host"] for z in planes}]
        tracks = [schedules(h, [z for z in planes if z["host"] == h["host"]], keys) for h in parents]
        cut, = {int(h["cut_frames"]) for h in parents}
        start = min(t[0] for t in tracks)
        check(size == len(counts) and first == int(c["first_pass"]) and
              sum(int(z["end"])-int(z["start"]) for z in edits[e]) == size, "duration change")
        refs = [sample(tracks, i+start) for i in range(size)]
        proof[e] = [v[2] for v in refs]
        if e in index:
            check(sha(geo.history.json_bytes(proof[e])) == index[e]["proposed_pair_keys_sha256"],
                  "inconsistent prior proposal")
        if counts[0]["border"]:
            for z in planes:
                ref, = [v for v in hist if v["event"] == e and v["identity"] == z["identity"]]
                check(sum(sample(tracks, i)[0] == z["identity"] for i in range(start, min(cut, size))) ==
                      int(ref["requests"]), "parent mismatch")
        if start:
            v, = [q for q in before if q["entry"] == e]
            check(refs[cut-start-1][:2] == (v["source"], int(v["structural_loop"])) and
                  refs[size-start-1][:2] == (v["source"], int(v["extended_loop"])) and
                  counts[-1]["held_at"] == v["held_still"], "entry phase drift")
        summary = Counter(dict.fromkeys(metrics[1:], 0))
        for i, (z, aligned) in enumerate(zip(counts, refs, strict=True)):
            old = int(z["prior_frame"])
            key = keys[z["cfr_source"]][int(z["cfr_at"])]
            actual = keys[z["held_source"]][int(z["held_at"])]
            check((i >= first or key == aligned[2]) and (i < first or
                  (z["cfr_source"], z["cfr_at"]) == (counts[first-1]["cfr_source"], counts[first-1]["cfr_at"])),
                  "not a terminal hold")
            item, = [u for u in edits[e] if int(u["start"]) <= old < int(u["end"])]
            target = int(item["out"])+old-int(item["start"])
            native = sample(tracks, i) if i >= start else None
            reason = classify(i, cut, start, i >= first, not start or i >= first+start,
                              native is None or native[2] != key, native[3] if native else "")
            if reason == "NO_BASE_KEY":
                summary["no_key"] += 1
            if reason == "ENTRY_OFFSET":
                summary["entry_offset"] += 1
            summary["legacy_skip"] += int(actual != key)
            if i < first:
                continue
            changed = aligned[2] != key
            inside = reason in ("SKIPPED_INTERVAL", "SKIPPED_REPEAT")
            extension = i >= cut
            voice = sum(max(0, min((old+1)*SPF, int(u["old_sample"])+int(u["old_length"]))-
                            max(old*SPF, int(u["old_sample"]))) for u in calls
                        if u["original"] == e and u["bus"] == "VOICE")
            page = any(int(p["original_first"]) <= old < int(p["original_end"]) for p in windows)
            signal = bool(raw[old*SPF:(old+1)*SPF].any())
            weight = "beyond" if extension else ("different" if inside else "same")
            summary[weight] += 1
            summary["voice_frames"] += int(inside and voice > 0)
            summary["page_frames"] += int(inside and page)
            summary["nonzero"] += int(inside and signal)
            summary["shift_free_changes"] += int(changed)
            details.append(dict(event=e, kept=keep, local=i, previous=old, unit=item["unit"], projected=target,
                                cfr_source=z["cfr_source"], cfr_at=z["cfr_at"], cut=cut, classification=reason,
                                request=native[0] if not extension else "", ordinal=native[1] if not extension else "",
                                aligned_trial=aligned[0], trial_at=aligned[1], aligned_change=changed,
                                mixed_signal=signal, voice_samples=voice, caption=page, apply=False))
        check(sum(summary[t] for t in ("same", "different", "beyond")) == pad, "unclassified hold")
        work.append(dict(event=e, kept=keep, frames=size, start=start, parent=cut, holds=pad, **summary,
                         trial_digest=sha(geo.history.json_bytes(proof[e])), render=False))
    for z in parts:
        a = int(z["start"])-int(positions[z["original"]][0]["prior_frame"])
        b = a+int(z["end"])-int(z["start"])
        check(proof[z["original"]][a:b] == proof[z["unit"]][:b-a], "different projected content")
    rollup = []
    for label in ("OLD", "PROJECTED"):
        rows = [z for z in work if label == "OLD" or z["kept"]]
        rollup.append(dict(clock=label, chapters=len(rows), **{k: sum(q.get(k, 0) for q in rows)
                                                              for k in metrics}))
    check(len(details) == 524 and rollup[1]["holds"] == 465 and rollup[1]["legacy_skip"] == 6 and
          all(q["classification"] == "SAME" for q in details if q["event"] == clocks.INTRO), "hold census")
    result = dict(group=1, counts=rollup, aliases_rechecked=4, still_held=True, render_allowed=False,
                  human_approved=False, upload=False, media_changed=False,
                  scope="Base layer only. Default parent ticks end at cut; aligned trial starts at first key and "
                        "continues beyond the cut only as a control. No guessed first image or border phase.")
    return stages.policy.outputs(result, pins, FILES=files, CHAPTERS=work, HOLDS=details, CLOCKS=rollup)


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
