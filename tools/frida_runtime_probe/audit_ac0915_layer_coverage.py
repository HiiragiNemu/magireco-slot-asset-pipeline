"""Audit ac0915 from original MovieLayer and both YUV planes through all three existing editions."""
import argparse
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np

from . import audit_native416_layer_handoffs as hand
from .audit_final_media_history import check, sha

bc, br, ass, geo, history, bg, mix = hand.bc, hand.br, hand.ass, hand.geo, hand.history, hand.bg, hand.mix
old = br.old
OUT = "ac0915_layer_coverage_v381_20261213"
V379 = "351BB0158F68E1A0A3E30F1075F7E2212D3F1E156E9C98DCFA91A17A996BFC27"
V380 = "048E540BF75DB8347F5CB54EAD655C1FA4E3D34A871F2F469555527175F34D37"
PREMIUM = ("ac0915_014", "ac0915_018", "ac0915_020")
UNLOADED = "unreachable_layers_excluded_by_exact_loader"


def load(root, pins):
    primary, index = ass.indexes(root, pins)
    media, _, _, _, scripts, chapters, parts, _ = ass.evidence(primary, index, 25, pins)
    path = scripts["ja"].parent/"PRODUCTION_MANIFEST.json"
    doc = geo.pinned(pins, path, pins[str(path)])
    v, route, au = [ass.ref(pins, doc["inputs"][name+"_authority"]) for name in ("visual", "route", "audio")]
    scenes = geo.keyed(v["events"], "event")
    check(all(p["layers"] == scenes[k][bc.VISIBLE] for k, p in parts.items()), "edition layer drift")
    binary = Path(geo.pinned(pins, mix.PLAN, mix.slots.V265)["binary"]["path"])
    history.link(pins, binary, geo.duo.abi.GAME)
    certified, _ = mix.certify(25, au, route, parts, binary, pins)
    events = geo.keyed(certified, "event")
    paths, = geo.readback(root, pins, bc.rel.OUT, bc.V376, ["ROUTES.csv"])
    original = geo.keyed([x for x in paths if x["group"] == "25"], "row")
    check(len(original) == 42 and set(events) == set(scenes), "different route universe")
    for q in route["routes"]:
        row = original.pop(str(q["route_index"]))
        seq = q["event_sequence"]
        check(q["dirinfo_kind"] == 40 and json.loads(row["selectors"]) == q["selector_raw_sequence"] and
              seq == row["events"].split(">") and
              [events[e]["mapped"] for e in seq] == q["canonical_presentation_sequence"], "selector alias")
    check(not original, "unread row")
    _, hosts, layers, parsed = br.game(root, pins, binary, selection=({"ac0915"}, (26, 58)))
    records, bindings = [], []
    bc.bind_family(25, root, pins, {str(path): pins[str(path)]}, hosts, layers, parsed, set(), set(),
                   {}, records, bindings)
    verified, cells = geo.readback(root, pins, bc.OUT, mix.V378, ["HOSTS.csv", "BINDINGS.csv"])
    for derived, prior in ((records, verified), (bindings, cells)):
        def key(x):
            return x["event"], x["host"], x.get("source", "")

        saved = {key(q): q for q in prior if q["event"] in scenes}
        for q in derived:
            old_row = saved.pop(key(q))
            check(all(str(v) == old_row[k] for k, v in q.items() if k not in ("focus", "rect")),
                  "previous layer model drift")
        check(not saved, "missing layer")
    return scenes, parts, events, hosts, media, chapters


def raw_sources(scenes, clocks, root, pins):
    catalog, excluded, specs, seen = {}, [], {}, set()
    for e, scene in sorted(scenes.items()):
        for u in scene[UNLOADED]:
            check(e in PREMIUM and u["runtime_load_disposition"] == "UNREACHABLE_LOADUSMFILEBYNAME_RETURNS_FALSE"
                  and "source" not in u, "unclassified movie")
            excluded.append(dict(event=e, name=u["source_name"], reason=u["runtime_load_disposition"]))
        for z in scene[bc.VISIBLE]:
            src = z["source"]
            old.register(root, pins, specs, src)
            key = src["global_index"]
            check(catalog.setdefault(key, src) == src and z["output_rect_xywh"] == [0, 0, 416, 232]
                  and tuple(z["physical_viewport_crop_ltrb"]) == bg.CROP, "remapped source")
            seen.add((e, z["parent_z2d"], z["source_name"]))
    check(len(catalog) == 42 and len(excluded) == 6 and len(seen) == 52 and len(specs) == 35, "asset coverage")
    decoded, sources, assets, masks = {}, {}, [], {}
    for key, src in sorted(catalog.items()):
        digest = src["sha256"]
        if digest not in decoded:
            proof = {}
            _, alpha = bg.unpack(src, clocks, pins, frame_ids=proof)
            pairs = list(zip(proof["color_frames"], proof["alpha_frames"], strict=True))
            check(len(pairs) == src["frame_count"], "unread frame")
            decoded[digest] = key, [sha((a+b).encode("ascii")) for a, b in pairs]
            if key == 7008:
                masks[key] = np.stack([bg.project(a, bg.CROP) < 6 for a in alpha])
            if key in (2296, 2297):
                check(np.all(alpha == 255), "premium base is not opaque")
            del alpha
        canonical, values = decoded[digest]
        sources[key] = values
        assets.append(dict(global_index=key, representative=canonical, same_bytes_as_earlier=key != canonical,
                           path=src["path"], sha256=digest, native_frames=len(values),
                           paired_frame_digest=bc.fingerprint(values), width=src["width"], height=src["height"]))
    return sources, assets, excluded, masks


def local_span(h, length):
    start, frames = int(h["start"]), int(h["frames"])
    check(int(h["cut_offset"]) == 0 and int(h["cut_frames"]) <= length, "unexpected local clock")
    ticks = br.movie_clock(json.loads(h["fields"]), json.loads(h["flags"]), frames, int(h["loop"]),
                           int(h["cut_frames"]))
    # Outside a host clock is unknown, not extra repeats or successful playback.
    return ticks + [None]*(length-len(ticks)), start


def schedule(scene, hosts, raw):
    length = scene["presentation_frame_count"]
    frames = [[] for _ in range(length)]
    picked = defaultdict(set)
    coverage = Counter()
    for layer in scene[bc.VISIBLE]:
        src = layer["source"]["global_index"]
        host = layer["parent_z2d"]
        ticks, origin = local_span(hosts[host], length)
        lo, end = layer["event_start_frame"], layer["event_end_frame_inclusive"]+1
        check(0 <= lo-origin < end-origin <= int(hosts[host]["frames"]) and
              end-lo <= len(raw[src]), "span outside source")
        for t, local in enumerate(ticks):
            if local is None or not lo <= origin+local < end:
                continue
            j = origin+local-lo
            picked[src].add(j)
            coverage[host, t] += 1
            frames[t].append((src, j, layer["effective_renderer_state"], tuple(layer["virtual_layer_rect_ltrb"])))
    for name, h in hosts.items():
        ticks, _ = local_span(h, length)
        check(all(coverage[name, t] == int(a is not None) for t, a in enumerate(ticks)), "host hole or overlap")
    return frames, picked


def stack_keys(frames, raw):
    """No OCR, labels or pHash. Keep order, both native streams, crop and blend per layer."""
    return [tuple((raw[k][j], blend, rect) for k, j, blend, rect in frame) for frame in frames]


def tail_matches(raw, picked, key):
    """Match a whole omitted suffix to contiguous, actually addressed samples; do not infer a loop phase."""
    first = len(picked[key])
    check(first and picked[key] == set(range(first)) and first < len(raw[key]), "not a suffix")
    suffix = raw[key][first:]
    out = []
    for other, seq in sorted(raw.items()):
        for j in range(len(seq)-len(suffix)+1):
            if seq[j:j+len(suffix)] == suffix and all(i in picked[other] for i in range(j, j+len(suffix))):
                out.append((other, j))
    return out


def partial_runs(left, right):
    """All maximal same-diagonal equal spans. Disjoint phases are separate, not additive savings."""
    index = defaultdict(list)
    for i, val in enumerate(right):
        if val:
            index[val].append(i)
    for i, val in enumerate(left):
        for j in index.get(val, ()):
            if i and j and left[i-1] and left[i-1] == right[j-1]:
                continue
            n = 1
            while i+n < len(left) and j+n < len(right) and left[i+n] and left[i+n] == right[j+n]:
                n += 1
            yield i, j, n


def picture_ledger(scenes, events, hosts, raw):
    models, used, census, bank, canonical, groups = {}, defaultdict(set), [], {}, {}, defaultdict(list)
    for h in hosts:
        groups[h["event"]].append(h)
    for e, scene in sorted(scenes.items()):
        frames, picked = schedule(scene, geo.keyed(groups[e], "host"), raw)
        for k, selected in picked.items():
            used[k].update(selected)
        keys = stack_keys(frames, raw)
        empty = [t for t, f in enumerate(keys) if not f]
        check(empty == ([96, 97, 98, 99] if e == "ac0915_011" else []), "unmapped cut time")
        picture = bc.fingerprint(keys)
        sound = events[e]["audio_text_sha"]
        visual = bank.setdefault(picture, e)
        combined = canonical.setdefault((picture, sound), e)
        check(combined == events[e]["mapped"], "old alias not supported by both streams and cue evidence")
        models[e] = keys
        census.append(dict(event=e, catalogue_visual=visual, catalogue_av=combined, frames=len(keys),
                           empty_local_movie=empty, symbolic_nodes=scene["runtime_symbolic_node_occurrences"],
                           movie_recipe_sha=picture, audio_text_sha=sound, native_screen_proven=False,
                           approved=False))
    check(len(bank) == 16 and len(canonical) == 18 and set(raw) == set(used), "wrong presentation counts")
    short = {k: len(v)-len(used[k]) for k, v in raw.items() if len(v) != len(used[k])}
    check(short == {2292: 11} and tail_matches(raw, used, 2292) == [(2293, 15), (2295, 15)],
          "missing or changed tail match")
    check(raw[2292][200:] != raw[2293][:11], "loop-start equality changed")
    check(models["ac0915_001"][:116] == models["ac0915_001"][116:], "intro halves changed")
    for e in PREMIUM:
        check(len(models[e]) == 260 and all(len(x) == 2 for x in models[e]), "missing premium layer")
        check([x[0][0] for x in models[e][149:]] == [raw[2297][j % 49] for j in range(111)],
              "different loop phase")
    return census, models, used


def overlap_ledger(census, models, cues, chapters):
    """Only identical whole sound/text was merged by the upstream catalogue."""
    by_event = {q["event"]: q["audio_text_sha"] for q in census}
    periods = defaultdict(list)
    for q in cues:
        e = q["event"]
        begin, end = int(chapters[e]["start_frame"])*mix.SPF, int(chapters[e]["end_frame_exclusive"])*mix.SPF
        x, y = int(q["start"]), int(q["end"])
        check(begin <= x < y <= end, "cue outside chapter")
        periods[e].append((x-begin, y-begin, q["bus"]+":"+q["request"]))

    def requests(e, t, n):
        return sorted(tag for x, y, tag in periods[e] if y > t*mix.SPF and x < (t+n)*mix.SPF)

    rows = []
    keys = [r["event"] for r in census if r["event"] == r["catalogue_av"]]
    for left, right in [(e, e) for e in keys] + list(combinations(keys, 2)):
        for a, b, n in partial_runs(models[left], models[right]):
            if n < 11 or (left == right and a+n > b):
                continue
            rows.append(dict(left=left, right=right, first_left=a, first_right=b, length=n,
                             left_audio=requests(left, a, n), right_audio=requests(right, b, n),
                             same_whole_audio_text=by_event[left] == by_event[right],
                             same_whole_movie=models[left] == models[right], cut_permitted=False))
    return rows


def measure_luma(plane, holes):
    check(plane.shape == holes.shape and holes.dtype == bool and plane.dtype == np.uint8 and
          plane.ndim == 3 and np.all(holes.any(axis=(1, 2))), "invalid luma mask")
    return np.array([float(frame[mask].mean()) for frame, mask in zip(plane, holes, strict=True)])


def dark_suffix(values):
    check(len(values) == 200 and np.isfinite(values).all(), "incomplete measurement")
    dark = np.flatnonzero(values < 20)
    check(len(dark) and dark[0] > 0 and np.all(np.diff(dark) == 1) and dark[-1] == len(values)-1 and
          values[:dark[0]].min() > 100, "ambiguous loss of base")
    return int(dark[0])+60


def check_media(media, chapters, parts, records, masks, pins):
    """Use the same nominal EF-LP alpha holes for every edition. Do not estimate timing by similarity."""
    rows = []
    holes = masks[7008]
    check(holes.shape == (200, 232, 416) and holes.sum(axis=(1, 2)).min() > 10000, "weak sample mask")
    for lang, entry in sorted(media.items()):
        path = Path(entry["review_file"])
        history.link(pins, path, entry["sha256"])
        check((entry["width"], entry["height"], entry["fps"], entry["frame_count"]) ==
              ("416", "232", "30/1", "3933"), "wrong old edition")
        with old.published(path) as stream:
            for c in chapters:
                e, start = c["event"], c["start_frame"]
                length = c["end_frame_exclusive"]-start
                buf = stream.read(length*old.FRAME)
                check(len(buf) == length*old.FRAME, "short chapter")
                if lang == "none":
                    check(sha(buf) == records[e]["published_sha"], "v370 video drift")
                if e not in PREMIUM:
                    continue
                raw = np.frombuffer(buf, np.uint8).reshape(length, old.FRAME)
                y = raw[:, :416*232].reshape(length, 232, 416)
                values = measure_luma(y[60:], holes)
                t = dark_suffix(values)
                at = t-60
                check(t == 150 and length == 260, "different premium boundary")
                sub, = parts[e]["subtitles"]
                rows.append(dict(edition=lang, file=str(path), sha256=entry["sha256"], event=e,
                                 voice=sub["voice_request_id"], voice_end_ms=sub["voice_end_ms"],
                                 chapter_first=start, model_loop_at=149, black_start=t,
                                 file_start=start+t, file_end=start+length, missing_underlay_frames=length-t,
                                 before_min=f"{values[:at].min():.4f}", after_max=f"{values[at:].max():.4f}",
                                 mask_min_pixels=int(holes.sum(axis=(1, 2)).min()),
                                 luma_sha256=sha(values.astype("<f8").tobytes()), human_pass=False))
    return rows


def audit(root):
    pins = {}
    scenes, parts, events, hosts, media, chapters = load(root, pins)
    units, clocks = geo.readback(root, pins, old.OUT, bg.states.V370, ["UNITS.csv", "SOURCE_CLOCKS.csv"])
    records = geo.keyed([q for q in units if q["group"] == "25"], "unit")
    timing, sounds = geo.readback(root, pins, mix.OUT, V379, ["CHAPTERS.csv", "CUES.csv"])
    chart = geo.keyed([x for x in timing if x["event"] in scenes], "event")
    cues = [x for x in sounds if x["event"] in scenes]
    handoffs, = geo.readback(root, pins, hand.OUT, V380, ["HANDOFFS.csv"])
    prior = Counter(x["case"] for x in handoffs if x["group"] == "25")
    check(prior == {hand.BUTTON: 12, hand.SHUTTER: 6, hand.RETURN: 6} and
          set(parts) == set(records) == set(chart) and len(cues) == 34, "scope mismatch")
    for c in chapters:
        e = c["event"]
        old_graph = old.rebuild(25, parts[e], parts)
        check(int(chart[e]["start_frame"]) == c["start_frame"] and
              int(chart[e]["end_frame_exclusive"]) == c["end_frame_exclusive"] and
              sha(old_graph.encode()) == records[e]["old_graph_sha"], "edition or schedule drift")
        if e in PREMIUM:
            check(old_graph.count("eof_action=pass:repeatlast=0") == 4 and
                  "loop=" not in old_graph, "different old loop treatment")
    raw, assets, excluded, masks = raw_sources(scenes, geo.keyed(clocks, "sha256"), root, pins)
    census, models, used = picture_ledger(scenes, events, hosts, raw)
    overlaps = overlap_ledger(census, models, cues, chart)
    for row in assets:
        k = row["global_index"]
        row.update(used_ordinals=len(used[k]), unconsumed=len(raw[k])-len(used[k]),
                   tail_witnesses=tail_matches(raw, used, k) if len(raw[k]) != len(used[k]) else [])
    measurements = check_media(media, chapters, parts, records, masks, pins)
    totals = Counter()
    loop_slots = sum(int(h["cut_frames"])-int(h["frames"]) for h in hosts
                     if h["event"] in PREMIUM and h["host"] != "ac8040_premia_EF")
    for row in measurements:
        totals[row["edition"]] += row["missing_underlay_frames"]
    check(len(measurements) == 9 and len(set(x["voice"] for x in measurements)) == 3 and
          totals == {"none": 330, "ja": 330, "zh": 330} and loop_slots == 333,
          "incomplete playback comparison")
    addressed = {raw[k][j] for k in raw for j in used[k]}
    check(addressed == {x for values in raw.values() for x in values}, "novel missing source frame")
    summary = dict(status="HOLD_REBUILD_PREMIUM_BASE", native_paths=42, source_events=len(census),
                   catalogue_movie_recipes=len({x["catalogue_visual"] for x in census}),
                   catalogue_with_sound_and_text=len(parts), loadable_ids=len(raw),
                   physical_sha256=len({x["sha256"] for x in assets}),
                   named_frame_count=sum(map(len, raw.values())),
                   physical_frames=sum(x["native_frames"] for x in assets if not x["same_bytes_as_earlier"]),
                   unique_decoded_plane_pairs=len(addressed), intervals_ge_11=len(overlaps),
                   unmatched_ids=len({x["name"] for x in excluded}), unavailable_occurrences=len(excluded),
                   symbolic_nodes=sum(x["symbolic_nodes"] for x in census), unconsumed_source_ordinals=11,
                   declared_loop_slots_per_edition=loop_slots, measured_bad_underlay_per_edition=totals["none"],
                   editions=len(media), measured_windows=len(measurements), old_frames=3933,
                   owner_transitions=dict(prior), no_new_source_for_unused_tail=True,
                   scope="Layer schedule only; no implicit carry, dynamic counter or inferred branch lifetime.",
                   publishable=False, approved=False, automatic_cuts=False, media_changes=0, review_changes=0)
    return br.speech.previous.policy.outputs(summary, pins, EVENTS=census, SOURCES=assets, UNLOADED=excluded,
                                             MATCHES=overlaps, MEASURED=measurements)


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
