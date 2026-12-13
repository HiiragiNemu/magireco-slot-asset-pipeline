"""Audit every pre-composition layer sample under the v356 entry map.

These are decoded planar-content identities, not claims that a renderer used a
particular branch or that a silent tail should be dropped.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import repair_ac1103_shared_entries as edit
from .audit_final_media_history import check, sha


OUT = "native416_ac1103_layer_coverage_v357_20261213"
V356 = "EBA315E59B0456BBCA195AF7FA425F383AE037C7334747CE7C6A47CDAAB4D69A"
dual, history = edit.dual, edit.history
geo, SPF = dual.geo, dual.SPF


def plane_keys(blob, row):
    n, w, h = (int(row[k]) for k in ("frames", "width", "height"))
    check(sha(blob) == row["raw_sha256"], "source bytes")
    expected = n*w*h*3//2
    yuv, extra = [dual.ao.media.decode(blob, f"0:v:{i}", "yuv420p") for i in (0, 1)]
    check(len(yuv) == len(extra) == expected, "dual stream lengths")
    y = np.frombuffer(extra, "u1").reshape(n, -1)[:, :h*w].copy()
    check(sha(y) == row["raw_y_sha256"], "alpha channel drift")
    color = np.frombuffer(yuv, "u1").reshape(n, -1)
    return [(w, h, sha(c), sha(a)) for c, a in zip(color, y, strict=True)]


def source_table(root, pins, schedule):
    refs, = geo.readback(root, pins, geo.OUT, dual.GEOMETRY, ["SOURCES.csv"])
    packages = dual.ao.containers(pins)
    table = geo.keyed(refs, "identity")
    keys = {}
    for identity in sorted({x["identity"] for x in schedule}):
        row = table[identity]
        kind, pos = identity.split(":")
        path, offsets = packages[kind]
        a, b = dual.ao.media.cri.slice_bounds(offsets, int(pos))
        check(path == Path(row["pack"]) and a == int(row["offset"]) and b-a == int(row["size"])
              and all(row["source"] == x["name"] and row["frames"] == x["frames"]
                      for x in schedule if x["identity"] == identity), "wrong slice or layer")
        with path.open("rb") as fh:
            fh.seek(a)
            keys[identity] = plane_keys(fh.read(b-a), row)
    return keys


def layer_clock(rows, chapters, keys):
    events = dual.geo.keyed(chapters, "event")
    active = defaultdict(list)
    for row in sorted(rows, key=lambda x: (int(x["slot"]), int(x["child_order"]), -int(x["tag"]))):
        e, identity = row["event"], row["identity"]
        local, samples = dual.indices(row, int(events[e]["frames"]))
        check(len(local) == int(row["destinations"]) and
              sha(np.column_stack((local, samples)).astype("<i4")) == row["frame_map_sha256"], "time map mismatch")
        layout = tuple(row[k] for k in ("slot", "child_order", "tag", "screen", "rectangle", "renderer_state"))
        for frame, ix in zip(local, samples, strict=True):
            active[e, int(frame)].append((layout, identity, int(ix), keys[identity][ix]))
    check(len(active) == 3071 and sum(map(len, active.values())) == 4877, "incomplete layer clock")
    return active


def resolve(event, local, spans):
    reverse = {v: k for k, v in edit.PAIRS.items()}
    target = event
    if event in edit.PAIRS and local >= edit.END:
        target = edit.PAIRS[event]
    elif event in reverse and local < edit.HEAD:
        target = reverse[event]
    x = spans[target]
    check(int(x["source_first"]) <= local < int(x["source_end_exclusive"]), "unmapped original")
    return target, int(x["start_frame"])+local-int(x["source_first"])


def match_layers(source, target):
    check(len(source) == len(target) > 0, "layer count")
    for before, after in zip(source, target, strict=True):
        check(before[0] == after[0] and before[2:] == after[2:], "nonidentical layer, phase or order")
        if before[1] != after[1]:
            check({before[1], after[1]} == {"main:2552", "main:2553"}, "unexpected substitution")


def coverage(clocks, spans, keys):
    rows, direct, removed = [], set(), set()
    visited = Counter()
    for (e, local), layers in sorted(clocks.items()):
        target, out = resolve(e, local, spans)
        retained = clocks[target, local]
        match_layers(layers, retained)
        if e == target:
            check(out not in direct, "duplicate direct destination")
            direct.add(out)
        else:
            removed.add((e, local))
        for depth, (before, after) in enumerate(zip(layers, retained, strict=True)):
            _, origin, ix, signature = before
            visited[origin, ix] += 1
            rows.append(dict(event=e, local_frame=local, depth=depth, source=origin, index=ix,
                             canonical_event=target, output_frame=out, canonical_source=after[1],
                             mode="DIRECT" if e == target else "SAME_LAYER" if origin == after[1] else "EQUAL_PLANES",
                             color_yuv_sha256=signature[2], alpha_y_sha256=signature[3]))
    check(direct == set(range(2781)) and len(removed) == 290, "timeline coverage")
    check(set(visited) == {(k, i) for k, v in keys.items() for i in range(len(v))}, "missing stream frame")
    return rows


def last_signal(wave, samples):
    check(wave.ndim == 2 and wave.shape[1] == 2 and 0 < samples <= len(wave)
          and np.isfinite(wave).all() and not wave[samples:].any(), "invalid or missing source signal")
    used = np.flatnonzero(wave[:samples].any(axis=1))
    return int(used[-1])+1 if len(used) else 0


def tails(chapters, cues, spans, pins):
    decoded = {}
    records = []
    for row in chapters:
        e = row["event"]
        if e in edit.PAIRS:
            continue  # The corresponding long entry supplies the common tail.
        n = int(row["frames"])
        end = 0
        for c in [x for x in cues if x["unit"] == e]:
            check(c["bus"] in ("VOICE", "SE") and c["request"] not in ("229", "947", "1040"), "excluded bus")
            path = Path(c["source"])
            digest = history.link(pins, path, c["sha256"])
            if digest not in decoded:
                decoded[digest] = dual.fx.source_wave(path, c["granule"])
            wave, delta = decoded[digest]
            check(len(wave) == c["granule"] and delta == c["decoder_delta"], "source voice alignment")
            active = last_signal(wave, c["samples"])
            if active:
                end = max(end, c["start_sample"]+active)
        first = int(row["first_pass"])
        page = int(row["last_caption"])
        a = max(first, page, (end+SPF-1)//SPF)
        check(0 < a <= n == int(spans[e]["source_end_exclusive"]), "tail bounds")
        b = int(spans[e]["end_frame_exclusive"])
        records.append(dict(event=e, last_nonzero_exclusive_sample=end, first_pass_frames=first,
                            last_subtitle_exclusive=page, silent_post_pass_frames=n-a, from_output=b-n+a,
                            end_output_exclusive=b, automatic_cut=False))
    return records


def audit(root):
    pins = {}
    schedule, chapters, cues, missing, secondary = geo.readback(root, pins, dual.OUT, edit.clock.device.lookup.V352,
        ["SCHEDULE.csv", "CHAPTERS.csv", "CUES.json", "UNBOUND.csv", "SECONDARY_HELD.csv"])
    edits, receipt, master = geo.readback(root, pins, edit.OUT, V356, ["SPANS.csv", "QA.json", "EDIT.json"])
    check(receipt["status"] == "INTERNAL_COMPARISON_HOLD" and not receipt["approved"] and
          master["rgb"] == edit.RGB_SHA and master["pcm"] == edit.PCM_SHA, "wrong comparison")
    for lang, data in receipt["editions"].items():
        history.link(pins, edit.path_at(root/edit.OUT, lang), data["sha256"])
    spans = geo.keyed(edits, "event")
    keys = source_table(root, pins, schedule)
    clocks = layer_clock(schedule, chapters, keys)
    result = coverage(clocks, spans, keys)
    timing = tails(chapters, cues, spans, pins)
    short, long = keys["main:2553"], keys["main:2552"]
    changed = [i for i, (s, l) in enumerate(zip(short, long, strict=True)) if s != l]
    check(changed == list(range(39, 91)) and all(s[3] == l[3] for s, l in zip(short, long, strict=True)),
          "different S/L layer scope")
    counts = Counter(x["mode"] for x in result)
    check(len(schedule) == 53 and len(keys) == 35 and len(result) == 4877 and
          counts["EQUAL_PLANES"] == 88 and len(missing) == 10 and len(secondary) == 2, "inventory drift")
    report = dict(status="LAYER_CONTENT_CHECK_ONLY", retained_movie_frames=2781, old_placements=len(schedule),
                  old_layer_samples=len(result), distinct_bound_sources=len(keys), by_mode=dict(counts),
                  source_frame_positions=sum(map(len, keys.values())), s_l_changed_half_open=[39, 91],
                  post_pass_silent_frames=sum(x["silent_post_pass_frames"] for x in timing),
                  unbound_placements=len(missing), excluded_secondary=len(secondary), visibility_proven=False,
                  automatic_cut=False, approved=False, release_changed=False)
    data = {"SUMMARY.json": history.json_bytes(report), "LAYERS.csv": history.csv_bytes(result),
            "TAILS.csv": history.csv_bytes(timing), "INPUTS.json": history.json_bytes(pins)}
    data["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(data.items())).encode()
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    proof = audit(args.root)
    if args.save:
        folder = args.root/OUT
        folder.mkdir(exist_ok=True)
        history.save(folder, proof)
    print(proof["SUMMARY.json"].decode(), sha(proof["SHA256SUMS.txt"]))
