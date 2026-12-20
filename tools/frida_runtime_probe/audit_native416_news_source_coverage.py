"""Census of exact source picture pairs for ac7205, without equating a repeated frame to a skippable scene."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_native416_entry_effects as channels
from . import audit_native416_news_legacy_ordinals as old
from .audit_final_media_history import check, sha

geo, fam, stages, clocks = old.geo, old.fam, old.stages, old.clocks
OUT = "native416_news_source_coverage_v566_20261216"
V565 = "515F403F54562976102AE19A95C69825CCBA5A356231B21E963178FE327846C4"
FRAME = {"patch:1508", "patch:1509"}


def load(root, pins):
    layers, hosts = geo.readback(root, pins, *clocks.V320, ["LAYERS.csv", "HOSTS.csv"])
    refs, proposed = geo.readback(root, pins, *clocks.V440, ["INPUTS.json", "CHAPTERS.csv"])
    chapters = clocks.base.held.reference(root, pins, "1")["mix"]["chapters"]
    documents = {Path(p).stem: geo.pinned(pins, Path(p), h) for p, h in refs.items()
                 if Path(p).parent.name == "events" and Path(p).stem.startswith("ac7205_")}
    layers = [s for s in layers if s["event"] in documents]
    hosts = {(s["event"], s["host"]): s for s in hosts if s["event"] in documents}
    keep = {s["event"] for s in proposed}
    check(len(documents) == len(chapters) == 21 and documents.keys() == {c["event"] for c in chapters}
          and len(keep) == 17 and keep < documents.keys() and clocks.DEFER not in documents and len(layers) == 55,
          "not the same scope")
    return layers, hosts, documents, chapters, keep


def sources(root, pins, layers):
    packs, bound = geo.pictures(root, pins)
    keys, proof = {}, []
    for identity in sorted({s["identity"] for s in layers}):
        rows = [s for s in layers if s["identity"] == identity]
        b = bound[identity]
        check(all((s["source"], s["source_frames"], s["width"], s["height"], s["blend"], s["opacity"]) ==
                  (b["name"], b["frames"], "416", "232", "0", "1.0") for s in rows), "source drift")
        color, alpha, ids, info = channels.planes(packs, dict(b, width=416, height=232), b["raw_sha256"])
        check(info["alpha_max"] == 255 and info["alpha_min"] == (0 if identity in FRAME else 255),
              "unexpected movie opacity")
        del color, alpha
        check(len(ids) == int(b["frames"]) and all(len(key) == 128 for key in ids), "plane hash")
        keys[identity] = ids
        proof.append(info | dict(name=b["name"], placement_count=len(rows), color_file_sha=b["mp4_sha256"]))
    return keys, proof, bound


def clip_list(doc, layers, bound, pins, keys):
    rows = {s["source"]: s for s in layers}
    check(len(rows) == len(layers) and doc["video_extension_policy"] == "hold_last_frame", "layer role")
    sequence, omitted, border, clips = [], [], "", []
    for z in doc["clips"]:
        layer = rows.pop(z["dgm_name"])
        identity = layer["identity"]
        n = len(keys[identity])
        check(z["source_frame_count"] == n and z["source_sha256"] == bound[identity]["mp4_sha256"],
              "wrong source version")
        geo.history.link(pins, Path(z["path"]), z["source_sha256"])
        if z["dgm_role"] == "loop_screen_overlay":
            check(identity in FRAME and not border and z["event_start_ms"] == 0, "unknown frame")
            border = identity
        else:
            check(z["dgm_role"] == "background" and identity not in FRAME and
                  round(z["event_start_ms"]*.03) == len(sequence), "nonlinear background")
            sequence.extend((identity, i) for i in range(n))
            clips.append(z)
    for s in rows.values():
        identity = s["identity"]
        other, = [t for t, _ in sequence if keys[t] == keys[identity] and _ == 0]
        check(bound[other]["raw_sha256"] == bound[identity]["raw_sha256"], "uncovered interval")
        omitted.append(identity)
    check(0 < len(sequence) <= doc["render_frame_count"], "missing or truncated event")
    return sequence, border, clips, omitted


def check_plain(clips, held):
    parts = [old.cadence.frames(old.cadence.media.decode(Path(z["path"]), fmt="yuv420p"),
                                z["source_frame_count"]) for z in clips]
    pad = len(held)-sum(map(len, parts))
    check(pad >= 0, "negative hold")
    raw = np.vstack(parts+[np.repeat(parts[-1][-1:], pad, axis=0)])
    check(np.array_equal(held, old.encode(raw)), "no exact plain replay")
    return sha(raw)


def source_key(keys, seq, frame, base, border):
    check(0 <= base < len(seq) and ((not frame and border is None) or
          (frame in FRAME and 0 <= border < len(keys[frame]))), "index outside media")
    part, position = seq[base]
    return keys[part][position], keys[frame][border] if frame else ""


def distinct(keys, frame):
    return {k for p, values in keys.items() if (p in FRAME) == frame for k in values}


def coverage(keys, held, fixed, inside):
    result = []
    for identity, values in keys.items():
        border = identity in FRAME
        for i, key in enumerate(values):
            old_count = held[key]
            new_count = fixed[key]
            if old_count:
                status = "PRESENT"
            elif new_count:
                status = "RECOVER_ON_INTEGER_GRID"
            else:
                status = "OUTSIDE_EXISTING_EDIT"
            result.append(dict(identity=identity, index=i, role="BORDER" if border else "BODY",
                               yuv_sha256=key[:64], alpha_sha256=key[64:], held_occurrences=old_count,
                               aligned_occurrences=new_count, nominal_first_pass=key in inside, status=status))
    return result


def build(root):
    pins = {}
    layers, hosts, docs, chapters, keep = load(root, pins)
    keys, proof, bound = sources(root, pins, layers)
    summary, markers = geo.readback(root, pins, old.OUT, V565, ["CHAPTERS.csv", "ORDINALS.csv"])
    files, = geo.readback(root, pins, clocks.OUT, old.terminal.V562, ["FILES.csv"])
    none, = [z for z in files if z["edition"] == "none"]
    path = Path(none["path"])
    geo.history.link(pins, path, none["sha256"])
    full = old.cadence.frames(old.cadence.media.decode(path, fmt="yuv420p"), 3827)
    by_event = geo.keyed(summary, "event")
    grid = {(z["event"], int(z["frame"])): z for z in markers}
    held, aligned, retained, inside = Counter(), Counter(), Counter(), set()
    reports, trace, aliases = [], [], []
    for z in layers:
        e, s = z["event"], z["identity"]
        host = hosts[e, z["host"]]
        start, stop, cut = (int(z[k]) for k in ("first", "end", "cut_frames"))
        check(host["status"] == z["status"] == "STRUCTURAL_KEY" and start >= int(host["start"]) and
              len(keys[s]) == stop-start and host["cut_frames"] == z["cut_frames"], "not one to one")
        inside.update(keys[s][:max(0, min(stop, cut)-start)])
    for c in chapters:
        e = c["event"]
        a, b = c["start_frame"], c["end_frame_exclusive"]
        doc = docs[e]
        check(doc["event"] == e and doc["render_frame_count"] == b-a and a == len(trace), "chapter drift")
        seq, border, clips, omitted = clip_list(doc, [z for z in layers if z["event"] == e], bound, pins, keys)
        picture = full[a:b]
        if border:
            stats = by_event[e]
            check(stats["overlay"] == border and sha(picture) == stats["delivered_yuv"]
                  and int(stats["start"]) == a, "unverified border")
            raw = stats["raw_sha256"]
        else:
            raw = check_plain(clips, picture)
        for k in omitted:
            aliases.append(dict(event=e, identity=k, reason="IDENTICAL_FIRST_PASS_SOURCE", drop_interval=False))
        pairs, candidates = [], []
        for i in range(b-a):
            base, fg = min(i, len(seq)-1), i if border else None
            if border:
                z = grid.pop((e, i))
                check(int(z["global_frame"]) == a+i and z["border"] == border and
                      int(z["cfr_base"]) == base and int(z["cfr_border"]) == i, "unbound ordinal")
                old_bg, old_fg = int(z["held_base"]), int(z["held_border"])
            else:
                old_bg, old_fg = base, fg
            prior = source_key(keys, seq, border, old_bg, old_fg)
            new = source_key(keys, seq, border, base, fg)
            pairs.append(prior)
            candidates.append(new)
            p, q = seq[old_bg]
            x, y = seq[base]
            trace.append(dict(event=e, frame=i, prior_frame=a+i, held_source=p, held_at=q, border=border,
                              held_border=old_fg, cfr_source=x, cfr_at=y, cfr_border=fg, projected=e in keep,
                              held_tuple=sha("".join(prior).encode()), aligned_tuple=sha("".join(new).encode())))
        held.update(pairs)
        aligned.update(candidates)
        if e in keep:
            retained.update(candidates)
        reports.append(dict(event=e, frames=b-a, first_pass=len(seq), pad=b-a-len(seq), old_keys=len(set(pairs)),
                            aligned_keys=len(set(candidates)), projected=e in keep,
                            adjacent_equal=sum(t == u for t, u in zip(pairs, pairs[1:])),
                            rendered_yuv_sha256=sha(picture), prior_input_sha256=raw, release=False))
    check(len(trace) == len(full) and not grid and set(retained) == set(aligned)
          and sum(retained.values()) == 3125 and len(aliases) == 3, "incomplete projection")

    def occurrences(counter):
        values = Counter()
        for (body, frame), count in counter.items():
            values[body] += count
            if frame:
                values[frame] += count
        return values

    before, after = occurrences(held), occurrences(aligned)
    census = coverage(keys, before, after, inside)
    body, frame = distinct(keys, False), distinct(keys, True)
    check(not body & frame and len(body) == 1346 and len(frame) == 1250 and
          body - before.keys() == {keys["patch:1497"][59]} and
          not body - after.keys() and not inside - before.keys(), "unexpected missing picture")
    counts = Counter(z["status"] for z in census)
    check(counts["RECOVER_ON_INTEGER_GRID"] == 169 and counts["OUTSIDE_EXISTING_EDIT"] == 230
          and (len(held), len(aligned)) == (2814, 2918), "source coverage changed")
    result = dict(group=1, sources=len(keys), source_positions=len(census), distinct_body=len(body),
                  distinct_border=len(frame), held_body=len(body & before.keys()), held_border=len(frame & before.keys()),
                  aligned_body=len(body & after.keys()), aligned_border=len(frame & after.keys()),
                  nominal_first_pass=len(inside), nominal_missing=0, chapters=len(reports), exact_decoded=len(reports),
                  original_frames=len(trace), held_tuples=len(held), aligned_tuples=len(aligned),
                  projected_frames=sum(retained.values()), projected_tuples=len(retained), frame_classes=counts,
                  still_held=True, render_allowed=False, human_approved=False, upload=False,
                  scope="Source planes before blending. Neither final pixel identity nor availability in natural play. "
                        "Ordinal counterfactual only. Do not remove isolated repeated frames. Border lifetime unresolved.")
    return stages.policy.outputs(result, pins, SOURCES=proof, INPUT_KEYS=census, CHAPTERS=reports, TRACE=trace,
                                 ALIASES=aliases)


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
