"""Pin the actual button/predecessor pairs, then discriminate conditional compositor clocks.

No screen grab, route promotion, or assumption that SetScene observes a cut at its end.
Times are zero-based logical frames, not packet timestamps or measured display times.
"""
import argparse
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np

from . import audit_native416_branch_edits as br
from . import audit_native416_release_order as rel
from . import repair_ac0917_editorial_control as ctl
from .audit_final_media_history import check, sha

geo, history, bg, ass = br.geo, br.history, br.bg, br.ass
OUT = "native416_button_continuity_v378_20261213"
V376 = "721ADD0A92359FDCB057DAAA663AE3EA7D79E73E0EA83631F350D5E2CA6F754C"
FAMILIES = {i: br.old.GROUPS[i] for i in bg.TARGETS}
MODES = ("CLEAR", "FREEZE", "ADVANCE", "RESTART", "ONE_TICK_LATE")
VISIBLE = "layers_in_render_pass_order_under_to_top"
TRUNCATED = "loadable_layers_excluded_by_exact_parent_clock"


def route_edges(routes, rows, buttons):
    """Cross-reference the original path, never a neighbour in a reordered anthology."""
    lookup = geo.keyed(rows, "row")
    check(set(lookup) == {str(j) for j in routes}, "wrong route scope")
    for j, seq in routes.items():
        rec = lookup[str(j)]
        check(json.loads(rec["selectors"]) == [a for a, _ in seq] and
              rec["events"].split(">") == [e for _, e in seq] and
              rec["native_session_proven"] == "False", "unexpected release path")
    for b in buttons:
        j, pos = b["route"], b["position"]
        rec = lookup[str(j)]
        seq = routes[j]
        check(0 <= pos < len(seq)-1 and b["previous"] == (seq[pos-1][1] if pos else "") and
              seq[pos] == (b["selector"], b["button"]) and seq[pos+1][1] == b["next"] and
              rec["bound_units"].split(">")[pos] == b["unit"], "predecessor or alias mismatch")


def timeline(spans, ticks, length):
    """Require exactly one applicable MovieLayer per local frame for the diagnostic subset."""
    lookup = [None]*length
    for lo, hi, key in spans:
        check(0 <= lo < hi <= length and not any(lookup[lo:hi]), "overlap or out-of-bounds MovieLayer")
        lookup[lo:hi] = [(key, j) for j in range(hi-lo)]
    check(all(lookup) and all(t is not None and 0 <= t < length for t in ticks), "hole in MovieLayer clock")
    return [lookup[t] for t in ticks]


def hypotheses(schedule, cut, length):
    check(0 < cut and 0 < length and cut+length < len(schedule), "insufficient projection")
    return dict(CLEAR=[None]*length, FREEZE=[schedule[cut-1]]*length,
                ADVANCE=schedule[cut:cut+length], RESTART=schedule[:length],
                ONE_TICK_LATE=schedule[cut+1:cut+length+1])


def binding(cell, movie, compiled, start, end, pins):
    src = movie["source"]
    check(src["global_index"] == compiled["compiled_table_index"] and
          src["official_name"] == movie["source_name"] == cell["source"] and
          f'{src["package"]}:{src["package_index"]}' == cell["identity"] and
          src["frame_count"] == int(cell["source_frames"]) >= end-start and
          (src["width"], src["height"]) == (int(cell["width"]), int(cell["height"])) and
          movie.get("authored_event_start_frame", movie.get("event_start_frame")) == start and
          movie["authored_frame_count"] == end-start, "MovieLayer or CRI identity")
    return history.link(pins, Path(src["path"]), src["sha256"])


def geometry(movie, raw, layer, known):
    check(movie["owning_gdp_layer_index"] == layer and raw["effective_renderer_state"] == 1,
          "unexpected blend or GDP index")
    if "virtual_layer_rect_ltrb" not in movie:
        # The _002 LP is clipped out of the presentation. Only a counterfactual
        # clock may enter it, using an independently loadable copy of the same layer.
        check(movie["event"] == "ac0917_002" and movie["authored_event_start_frame"] == 270 and
              movie["schedule_disposition"] == "EXCLUDED_BY_EXACT_PARENT_EVENT_CLOCK_BEFORE_FIRST_FRAME",
              "unbound extrapolation")
        copies = [m for m in known if m["parent_z2d"] == movie["parent_z2d"] and
                  m["source_name"] == movie["source_name"] and m["source"] == movie["source"]]
        check(len(copies) == 1 and copies[0]["event"] == "ac0917_004", "missing alternate binding")
        movie = copies[0]
    rect = tuple(movie["virtual_layer_rect_ltrb"])
    check(movie["effective_renderer_state"] == 1 and
          movie["renderer_contract"]["gl_blend_func_separate"] == [770, 771, 1, 771] and
          tuple(movie["physical_viewport_crop_ltrb"]) == bg.CROP and
          (layer == 47 or (layer == 5 and rect == bg.CROP)), "wrong plane")
    return rect


def bind_family(n, root, pins, prior, hosts, cells, parsed, focus, buttons, sources, records, bindings):
    family = FAMILIES[n]
    plan_path, = [Path(k) for k in prior if k.endswith("PRODUCTION_MANIFEST.json")
                  and f"_{family}_exhaustive_" in Path(k).parents[1].name]
    doc = geo.pinned(pins, plan_path, prior[str(plan_path)])
    v = ass.ref(pins, doc["inputs"]["visual_authority"])
    chunks = geo.keyed(ass.ref(pins, v["inputs"][1])["z2d_chunks"], "name")
    p = ass.ref(pins, v["inputs"][0])["inputs"]
    runtime = geo.pinned(pins, Path(p["runtime_scene_motion"]), p["runtime_scene_motion_sha256"])["events"]
    check(v["inputs"][3]["sha256"] == geo.duo.GDP, "wrong project")
    mapping = bg.layer_map(ass.ref(pins, v["inputs"][3])["project"]["layers"])
    known = [m for e in v["events"] for m in e[VISIBLE]]
    all_movies = known + [m for e in v["events"] for m in e.get(TRUNCATED, [])]
    movies = {(m["event"], m["parent_z2d"], m["source_name"]): m for m in all_movies}
    census = {(c["event"], c["host"], c["source"]): c for c in cells if c["family"] == family}
    check(len(movies) == len(all_movies), "ambiguous MovieLayer")
    clocks = {}
    for h in hosts:
        if h["family"] != family:
            continue
        event, name = h["event"], h["host"]
        chunk = chunks[name]
        history.link(pins, Path(chunk["path"]), h["sha256"])
        ticks, raw, record = br.bind_host(h, runtime[event], parsed, chunk, mapping)
        records.append(record)
        spans = []
        for item, compiled in zip(raw, chunk["movie_layers"], strict=True):
            stem = item["movie_media_reference"].removesuffix(".dgm")
            key = event, name, stem
            cell = census.pop(key)
            lo, hi = item["start_frame"], item["end_frame_inclusive"]+1
            a, b = int(h["start"])+lo, int(h["start"])+hi
            check(int(cell["first"]) == a and int(cell["end"]) == b and
                  compiled["cri_lookup_base_name"] == stem and
                  compiled["compiled_table_present"] == bool(cell["identity"]) and
                  item["effective_renderer_state"] == compiled["effective_renderer_state"], "remapped span")
            bound = dict(event=event, host=name, source=stem, start=a, end=b, identity=cell["identity"],
                         sha256="", source_frames="", focus=event in focus, rect="", outside_parent=False)
            bindings.append(bound)
            if not cell["identity"]:
                check(event not in focus and key not in movies and compiled["compiled_table_index"] is None
                      and cell["status"] == "NO_TABLE_NAME", "missing diagnostic source")
                continue
            movie = movies.pop(key)
            digest = binding(cell, movie, compiled, a, b, pins)
            bound.update(sha256=digest, source_frames=movie["source"]["frame_count"],
                         outside_parent="virtual_layer_rect_ltrb" not in movie)
            if event in focus:
                rect = geometry(movie, item, record["layer"], known)
                bound.update(rect=rect)
                sources.setdefault(digest, movie["source"])
                spans.append((lo, hi, (digest, rect)))
        if event in focus:
            length, loop = int(h["frames"]), int(h["loop"])
            check(event not in clocks and int(h["start"]) == record["offset"] == 0 and
                  record["layer"] == (47 if event in buttons else 5) and record["flags"] == [0, 3, 1],
                  "non-singleton or unsupported source")
            extra = 0 if event in buttons else 97
            extended = br.movie_clock(json.loads(h["fields"]), record["flags"], length, loop, len(ticks)+extra)
            check(extended[:len(ticks)] == ticks, "prefix mismatch")
            clocks[event] = dict(cut=len(ticks), loop=loop, length=length,
                                 schedule=timeline(spans, extended, length),
                                 first=timeline(spans, list(range(length)), length))
    check(not movies and not census and set(clocks) == focus, "coverage loss")
    return clocks


def inputs(root, pins):
    prior, _, positions, table, raw = bg.evidence(root, pins)
    buttons, masks = geo.readback(root, pins, bg.OUT, ctl.V372, ["BUTTONS.csv", "MASKS.csv"])
    underlays, = geo.readback(root, pins, bg.states.OUT, bg.V371, ["UNDERLAYS.csv"])
    routes, = geo.readback(root, pins, rel.OUT, V376, ["ROUTES.csv"])
    binary = Path(geo.pinned(pins, root/br.sc.COVER/"SUMMARY.json", br.sc.BASE)["inputs"]["binary"]["path"])
    history.link(pins, binary, geo.duo.abi.GAME)
    chain, hosts, layers, parsed = br.game(root, pins, binary, selection=(set(FAMILIES.values()), (461, 845)))
    sources, records, bindings, models, checked = {}, [], [], {}, []
    for n, f in FAMILIES.items():
        paths, scenes, runtime, gdp, selected = bg.context(n, root, pins, prior)
        groups = bg.match_routes(n, table, paths, runtime)
        mapping = bg.layer_map(gdp)
        roots = {q["event_id"]: bg.roots(q, runtime[q["event_id"]], mapping) for q in scenes}
        subset = [x for x in positions if int(x["group"]) == n]
        rows = bg.classify(groups, roots, selected, subset, n)
        route_edges(groups, [x for x in routes if x["family"] == f], rows)
        checked.extend(rows)
        focus = set(selected) | {x["previous"] for x in rows if x["previous"]}
        models.update(bind_family(n, root, pins, prior, hosts, layers, parsed, focus, selected, sources,
                                  records, bindings))
    check(history.csv_bytes(checked) == (root/bg.OUT/"BUTTONS.csv").read_bytes() and
          len(buttons) == len(checked) == 126 and len(models) == 52 and len(sources) == 58 and
          len(records) == 461 and len(bindings) == 845 and sum(b["focus"] for b in bindings) == 108,
          "projection scope drift")
    return raw, masks, underlays, checked, sources, models, records, bindings


def foregrounds(sources, raw, masks, pins):
    result = {}
    refs = {(m["sha256"], m["rect"]): m for m in masks}
    check(len(refs) == len(masks) == 8, "mask scope")
    for digest, src in sources.items():
        if src["width"] != 512:
            continue
        rgb, alpha = bg.unpack(src, raw, pins)
        for key in [k for k in refs if k[0] == digest]:
            ref = refs.pop(key)
            rect = tuple(int(t) for t in ref["rect"].strip("()").split(","))
            scaled = np.stack([bg.project(a, rect) for a in alpha])
            check(sha(alpha) == ref["native_sha"] and sha(scaled) == ref["projected_sha"] and
                  len(alpha) == int(ref["planes"]), "changed crop or mask")
            for j, frame in enumerate(rgb):
                result[((digest, rect), j)] = bg.project(frame, rect), scaled[j]
    check(not refs and len(result) == 348, "incomplete foreground")
    return result


def identity(p):
    return "" if p is None else f"{p[0][0]}:{p[1]}"


def fingerprint(seq):
    return sha(history.json_bytes(list(seq)))


def backgrounds(event, model, sources, raw, pins, shared, reuse, inventory):
    length, cut = model["length"], model["cut"]
    order = model["first"]
    selected = set().union(*hypotheses(model["schedule"], cut, 96).values()) - {None}
    palette, raw_ids, rendered = {}, {}, {}
    for digest, rect in dict.fromkeys(k for k, _ in order):
        check(rect == bg.CROP and sources[digest]["width"] == 416, "non-native underlay")
        if digest not in shared:
            frames = {}
            rgb, alpha = bg.unpack(sources[digest], raw, pins, frame_ids=frames)
            ids = list(zip(frames["color_frames"], frames["alpha_frames"], strict=True))
            hashes, images = [], {}
            for j, (color, mask) in enumerate(zip(rgb, alpha, strict=True)):
                picture = color if mask.min() == 255 else geo.duo.source_over(np.zeros_like(color), color, mask)
                hashes.append(sha(picture))
                if ((digest, rect), j) in selected or reuse[digest] > 1:
                    images[j] = picture.copy()
            del rgb, alpha, color, mask, picture
            shared[digest] = ids, hashes, images
        ids, hashes, images = shared[digest]
        for j in range(len(ids)):
            token = ((digest, rect), j)
            raw_ids[token], rendered[token] = ids[j], hashes[j]
            if token in selected:
                palette[token] = images[j]
        reuse[digest] -= 1
        if not reuse[digest]:
            del shared[digest]
    check(selected == palette.keys(), "missing clock input")
    start = model["loop"]
    lp = order[start:]
    beyond = []
    if event == "ac0915_007":
        key, j = order[start-1]
        tail = sources[key[0]]["frame_count"]-j-1
        check(tail == 11 and len(lp) >= tail, "unexpected 007 tail")
        beyond = [(key, j+t+1) for t in range(tail)]
    inventory.append(dict(previous=event, cut=cut, first_pass=length, loop_start=start, loop_length=len(lp),
                          terminal=identity(model["schedule"][cut-1]), advance=identity(model["schedule"][cut]),
                          intro_sha=fingerprint(raw_ids[x] for x in order[:start]),
                          loop_sha=fingerprint(raw_ids[x] for x in lp),
                          loop_raw_states=len({raw_ids[x] for x in lp}),
                          loop_rgb_states=len({rendered[x] for x in lp}), source_surplus=len(beyond),
                          surplus_raw_equal=sum(raw_ids[x] == raw_ids[y] for x, y in zip(beyond, lp)),
                          surplus_rgb_equal=sum(rendered[x] == rendered[y] for x, y in zip(beyond, lp))))
    return palette


def discriminate(pictures):
    """Earliest exact difference, plus a robust high-contrast discriminator, never a match threshold."""
    check(len(pictures) == 2 and pictures[0].dtype == pictures[1].dtype == np.uint8 and
          pictures[0].shape == pictures[1].shape and pictures[0].ndim == 4 and
          pictures[0].shape[-1] == 3 and len(pictures[0]) > 0, "incompatible projections")
    x, y = pictures
    first = np.flatnonzero(np.any(x != y, axis=(1, 2, 3)))
    # Count RGB differences >=16 per pixel, one count regardless of channels.
    # Exact hashes and the first divergent tick remain independent of this locator.
    high = np.zeros(len(x), dtype=np.int64)
    for j in range(0, len(x), 12):
        block = slice(j, j+12)
        delta = np.abs(x[block].astype(np.int16)-y[block])
        high[block] = ((delta[..., 0] >= 16) | (delta[..., 1] >= 16) |
                       (delta[..., 2] >= 16)).sum(axis=(1, 2))
    best = int(high.argmax())
    return dict(differing_frames=len(first), first_diff=int(first[0]) if len(first) else "",
                best_tick=best if high[best] else "", pixels_16=int(high[best]))


def evaluate(prev, button, model, foreground, pictures, pairs):
    frames = len(foreground)
    seqs = hypotheses(model["schedule"], model["cut"], frames)
    out = {}
    for mode, seq in seqs.items():
        image = np.empty((frames, 232, 416, 3), np.uint8)
        empty = np.zeros_like(image[0])
        for j, ((rgb, mask), token) in enumerate(zip(foreground, seq, strict=True)):
            image[j] = geo.duo.source_over(empty if token is None else pictures[token], rgb, mask)
        out[mode] = image, sha(image)
    for a, b in combinations(MODES, 2):
        if b == "ONE_TICK_LATE" and a != "ADVANCE":
            continue
        diff = discriminate((out[a][0], out[b][0]))
        check((out[a][1] == out[b][1]) == (not diff["differing_frames"]), "equality contradiction")
        tick = diff["best_tick"]
        pairs.append(dict(previous=prev, button=button, a=a, b=b, frames=frames, **diff,
                          a_sample=identity(seqs[a][tick]) if tick != "" else "",
                          b_sample=identity(seqs[b][tick]) if tick != "" else ""))
    return {k: v[1] for k, v in out.items()}


def aliases(underlays, models, results):
    rows = []
    check(len({x["all_button_inputs"] for x in underlays}) == 1, "different media in alias class")
    for x in underlays:
        prev = x["predecessor"]
        m = models[prev]
        check(m["cut"] == int(x["frames"]) == 142 and m["loop"] == 30 and m["length"] == 80 and
              identity(m["schedule"][141]) == x["parent_movie_sha"]+":"+x["parent_movie_index"],
              "prior anchor drift")
        button, prior = x["unit"].split("@")
        other, rep = x["representative"].split("@")
        check(prior == prev and other == button == "ac4901_091" and
              (prev != rep) == (x["classification"] == "MODEL_ALIAS"), "wrong alias class")
        if prev != rep:
            a, b = results[prev, button], results[rep, button]
            rows.append(dict(previous=prev, reference=rep, button=button,
                             **{key: a[key] == b[key] for key in MODES},
                             advance_vs_late=a["ADVANCE"] == b["ONE_TICK_LATE"],
                             merge_permitted=False))
    check(len(rows) == 13 and len({x["previous"] for x in rows}) == 13, "wrong alias count")
    return rows


def audit(root):
    pins = {}
    raw, masks, prior, checked, sources, models, records, bindings = inputs(root, pins)
    faces = foregrounds(sources, raw, masks, pins)
    combinations_by_event = defaultdict(set)
    for row in checked:
        face = models[row["button"]]
        check(face["cut"] == face["length"] == row["button_cut_frames"] in (84, 96)
              and all(token in faces for token in face["schedule"]), "wrong button clock")
        if row["previous"]:
            combinations_by_event[row["previous"]].add(row["button"])
    reuse = Counter(k for e in combinations_by_event for k in {x[0][0] for x in models[e]["first"]})
    shared, inventory, pairs, results = {}, [], [], {}
    for prev in sorted(combinations_by_event):
        model = models[prev]
        pictures = backgrounds(prev, model, sources, raw, pins, shared, reuse, inventory)
        for button in sorted(combinations_by_event[prev]):
            face = models[button]
            projection = [faces[t] for t in face["schedule"]]
            results[prev, button] = evaluate(prev, button, model, projection, pictures, pairs)
        del pictures
    check(not shared and not +reuse and len(inventory) == 33 and len(results) == 84 and len(pairs) == 588,
          "skipped comparison")
    rows = []
    for row in checked:
        prev, button = row["previous"], row["button"]
        hashes = results[prev, button] if prev else dict.fromkeys(MODES, "")
        rows.append(dict(**row, **hashes, logical_cut=models[prev]["cut"] if prev else "",
                         models_distinct=len(set(hashes.values())) if prev else "", release=False))
    alias_rows = aliases(prior, models, results)
    totals = []
    for n, family in FAMILIES.items():
        items = [x for x in rows if x["group"] == n]
        active = [x for x in items if x["previous"]]
        totals.append(dict(group=n, family=family, positions=len(items), empty=len(items)-len(active),
                           dependent=len(active), states=len({(x["previous"], x["button"]) for x in active}),
                           foreground_assets=len({x["CLEAR"] for x in active}),
                           **{mode: len({x[mode] for x in active}) for mode in MODES[1:]}))
    summary = dict(status="HOLD_CONDITIONAL_BACKGROUND", families=list(FAMILIES.values()),
                   routes=sum(q[1] for q in bg.TARGETS.values()), positions=len(rows),
                   no_prior=sum(x["empty"] for x in totals), unique_pairs=len(results), hosts=len(records),
                   layers=len(bindings), diagnostic_sources=len(sources),
                   source_frames=sum(s["frame_count"] for s in sources.values()),
                   loop_dynamic=sum(x["loop_rgb_states"] > 1 for x in inventory),
                   ablation_equal={a+"__"+b: sum(not q["differing_frames"] for q in pairs
                                                if q["a"] == a and q["b"] == b)
                                   for a, b in dict.fromkeys((q["a"], q["b"]) for q in pairs)},
                   alias_equal={key: sum(x[key] for x in alias_rows) for key in (*MODES, "advance_vs_late")},
                   ac4901_091={mode: len({x[mode] for (p, b), x in results.items() if b == "ac4901_091"})
                               for mode in MODES},
                   scope="Only GDP 5 and 47 over black. Counterfactual linear sampler, not observed GPU output.",
                   unresolved="Measure prior owner, switch tick, phase, exit and player state in one run.",
                   playback_verified=False, publishable=False, merge_permitted=False, media_changes=0,
                   review_changes=0)
    return br.speech.previous.policy.outputs(summary, pins, BUTTONS=rows, PREDICTIONS=pairs,
                                             ALIASES=alias_rows, FAMILIES=totals, PREDECESSORS=inventory,
                                             HOSTS=records, BINDINGS=bindings)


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
