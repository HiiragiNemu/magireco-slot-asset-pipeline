"""ac4901 local-layer audit: compare the entire parent-clock table to the archived chapter recipes."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_ac4901_button_lineage as lineage
from . import repair_ac0915_editorial_control as native
from .audit_final_media_history import check, sha

old, br, bg, bc, mix, island = lineage.old, lineage.br, lineage.bg, lineage.bc, lineage.mix, lineage.island
geo, ass, history = lineage.geo, lineage.ass, lineage.history
OUT = "ac4901_layer_inventory_v390_20261213"
V389 = "15732A76DE8B39739A088F3C582397871A6EED68B3624A7B154717131ADD2699"
F, GROUP = "ac4901", 27
BUTTONS = {"ac4901_091": 84, "ac4901_093": 84, "ac4901_094": 96}
SHUTTERS = {"ac4901_105", "ac4901_112", "ac4901_232"}


def load(root, pins):
    primary, index = ass.indexes(root, pins)
    _, _, evidence, _, scripts, chapters, parts, nodes = ass.evidence(primary, index, GROUP, pins)
    path = scripts["ja"].parent/"PRODUCTION_MANIFEST.json"
    doc = geo.pinned(pins, path, pins[str(path)])
    ref = doc["inputs"]
    auth, route, vis, lp = [ass.ref(pins, ref[name+"_authority"]) for name in ("audio", "route", "visual", "loop")]
    check(lp["inputs"]["output_projection"]["sha256"] == ref["visual_authority"]["sha256"]
          and lp["exact_slot_binary"]["sha256"] == geo.duo.abi.GAME, "timing lineage")
    binary = Path(lp["exact_slot_binary"]["path"])
    history.link(pins, binary, geo.duo.abi.GAME)
    certified, originals = mix.certify(GROUP, auth, route, parts, binary, pins)
    events = geo.keyed(certified, "event")
    scenes = geo.keyed(vis["events"], "event")
    check(set(events) == set(scenes) and
          {v["source"]["official_name"]: v["source"] for s in scenes.values()
           for v in s[bc.VISIBLE]} == lp["source_catalog"], "movie inventory")
    _, hosts, cells, parsed = br.game(root, pins, binary, selection=({F}, (335, 591)))
    records, bindings = [], []
    bc.bind_family(GROUP, root, pins, {str(path): pins[str(path)]}, hosts, cells, parsed, set(), set(),
                   {}, records, bindings)
    prior, sources = geo.readback(root, pins, bc.OUT, mix.V378, ["HOSTS.csv", "BINDINGS.csv"])
    for items, base in ((records, prior), (bindings, sources)):
        def key(x):
            return x["event"], x["host"], x.get("source", "")
        expected = {key(x): x for x in base if x["event"] in scenes}
        for x in items:
            q = expected.pop(key(x))
            check(all(str(v) == q[t] for t, v in x.items() if t not in ("focus", "rect")), "unbound host")
        check(not expected, "incomplete source table")
    return scenes, events, hosts, lp, parts, route, (evidence, scripts, chapters, nodes, originals)


def decode(root, pins, scenes, retain=()):
    """Bind both elementary streams, including aliases and unused source ordinals."""
    clocks, = geo.readback(root, pins, old.OUT, bg.states.V370, ["SOURCE_CLOCKS.csv"])
    masks, = geo.readback(root, pins, bg.OUT, bc.ctl.V372, ["MASKS.csv"])
    clocks = geo.keyed(clocks, "sha256")
    catalog, files, specs, raw, images, proof = {}, {}, {}, {}, {}, []
    for e, s in scenes.items():
        check(not s[island.UNLOADED] and not s.get(bc.TRUNCATED) and s["output_canvas"] == [416, 232],
              "unbound layer")
        for l in s[bc.VISIBLE]:
            src = l["source"]
            k, digest, rect = src["global_index"], src["sha256"], tuple(l["virtual_layer_rect_ltrb"])
            gl, blend = l["renderer_contract"]["gl_blend_func_separate"], l["effective_renderer_state"]
            check((blend == 1 and gl == [770, 771, 1, 771]) or
                  (blend == 3 and k in (7154, 7155) and gl == [770, 1, 1, 1]), "blend change")
            check(l["output_rect_xywh"] == [0, 0, 416, 232] and tuple(l["physical_viewport_crop_ltrb"]) == bg.CROP
                  and catalog.setdefault(k, (src, rect, blend)) == (src, rect, blend), "ambiguous geometry")
            if k in raw:
                continue
            old.register(root, pins, specs, src)
            if digest not in files:
                ids = {}
                rgb, alpha = bg.unpack(src, clocks, pins, frame_ids=ids)
                pairs = [sha((a+b).encode("ascii")) for a, b in
                         zip(ids["color_frames"], ids["alpha_frames"], strict=True)]
                if src["width"] == 512:
                    mask, = [x for x in masks if x["sha256"] == digest and x["rect"] == str(rect)]
                    check(e in BUTTONS and l["owning_gdp_layer_index"] == 47 and
                          mask["native_sha"] == sha(alpha) and
                          mask["projected_sha"] == sha(np.stack([bg.project(a, rect) for a in alpha])),
                          "button projection")
                else:
                    check((src["width"], src["height"]) == (416, 232) and rect == bg.CROP, "unknown crop")
                if blend == 3:
                    check(np.all(alpha == 255), "additive layer opacity")
                if l["owning_gdp_layer_index"] == 5 or k == 6974:
                    check(np.all(alpha == 255), "base layer transparency")
                keep = retain is None or digest in retain
                files[digest] = rect, pairs, native.project(rgb, alpha, rect) if keep else None
                del rgb, alpha
            area, raw[k], decoded = files[digest]
            check(area == rect and len(raw[k]) == src["frame_count"], "projection drift")
            if decoded is not None:
                images[k] = decoded
            proof.append(dict(source=k, name=src["official_name"], path=src["path"], sha256=digest,
                              frames=len(raw[k]), pairs=bc.fingerprint(raw[k]), layer=l["owning_gdp_layer_index"],
                              rect=rect, blend=blend))
    check(len(raw) == 194 and len(specs) == len(files) == 139 and sum(map(len, raw.values())) == 10792,
          "source census")
    return raw, images, proof


def expand(s, clock, hosts):
    """Expand archived loop-aware segments independently; do not infer playback from suffixes."""
    e, n = s["event"], s["presentation_frame_count"]
    check(clock["event"] == e and n == clock["presentation_frame_count"], "parent mismatch")
    bound = geo.keyed(clock["parent_z2d_schedules_in_gfdirection_order"], "parent_z2d")
    check(set(bound) == set(hosts) and clock["movie_parent_schedule_count"] == len(bound), "wrong host scope")
    pieces, count = defaultdict(list), 0
    for name, q in bound.items():
        h = hosts[name]
        check(q["event"] == e and q["motion_key_raw_floats"] == json.loads(h["fields"]) and
              q["motion_key_raw_flags"] == json.loads(h["flags"]) and q["cut"] == h["cut"] and
              q["scene_loop_frame"] == int(h["loop"]) and q["scene_end_frame_inclusive"]+1 == int(h["frames"]),
              "wrong parent rule")
        cursor = start = q["active_event_start_frame"]
        for i, p in enumerate(q["render_segments"]):
            size = p["frame_count"]
            key = (q["scene"], q["cut"], name, p["source_name"])
            check(p["projection_key"] == "|".join(key) and p["segment_index"] == i and
                  p["source_progression"] == "increment_1" and size > 0 and
                  p["event_start_frame"] == cursor and p["event_end_frame_inclusive"]+1 == cursor+size <= n and
                  p["scene_end_frame_inclusive"]+1 == p["scene_start_frame"]+size and
                  p["source_end_frame_inclusive"]+1 == p["source_start_frame"]+size, "segment clock")
            cursor += size
            count += size
            pieces[key].append(p)
        check(cursor == q["active_event_end_frame_inclusive"]+1 and
              cursor-start == q["scheduled_movie_frame_occurrences"], "parent extent")
    check(count == clock["scheduled_movie_frame_occurrences"], "segment total")
    frames = [[] for _ in range(n)]
    layers = []
    for z in s[bc.VISIBLE]:
        key = tuple(z[k] for k in ("scene", "cut", "parent_z2d", "source_name"))
        segs = pieces.pop(key)
        src = z["source"]
        for part in segs:
            a = part["source_start_frame"]
            check(0 <= a <= part["source_end_frame_inclusive"] < src["frame_count"] and
                  part["scene_start_frame"] == z["authored_event_start_frame"]-
                  int(hosts[key[2]]["start"])+a, "source phase")
            for t in range(part["frame_count"]):
                frames[part["event_start_frame"]+t].append((src["global_index"], a+t,
                    z["effective_renderer_state"], tuple(z["virtual_layer_rect_ltrb"])))
        layers.append(dict(z, loop_aware_render_segments=segs))
    check(not pieces, "orphan projection")
    return frames, layers


def schedule(scenes, events, hosts, lp, parts, raw):
    timelines = geo.keyed(lp["events"], "event")
    check(set(timelines) == set(scenes), "different event list")
    by_event, used = defaultdict(list), defaultdict(set)
    for h in hosts:
        by_event[h["event"]].append(h)
    clock, recipes, table, units, names = {}, {}, [], {}, {}
    for e, scene in sorted(scenes.items()):
        local = geo.keyed(by_event[e], "host")
        actual, chosen = island.schedule(scene, local, raw)
        prior, layers = expand(scene, timelines[e], local)
        check(actual == prior, "game clock contradicts archive: "+e)
        for k, span in chosen.items():
            used[k].update(span)
        stop = BUTTONS.get(e, len(actual))
        check(all(actual[:stop]) and not any(actual[stop:]), "unexpected hole")
        clock[e] = actual
        recipes[e] = island.stack_keys(actual, raw)
        video, audio = bc.fingerprint(recipes[e]), events[e]["audio_text_sha"]
        name = names.setdefault((video, audio), e)
        check(name == events[e]["mapped"], "unproven event alias")
        if e == name:
            units[e] = layers
        table.append(dict(event=e, mapped=name, frames=len(actual), active=stop, samples=sum(map(len, actual)),
                          recipe=video, sound_text=audio, missing_context=e in BUTTONS or e in SHUTTERS,
                          counter=scene["runtime_symbolic_node_occurrences"], display_proven=False))
    check(len(names) == 203 and len(table) == 205 and len(parts) == 220 and
          {q["event"] for q in parts.values()} == set(units) and sum(q["samples"] for q in table) == 40326,
          "scope drift")
    for u, q in parts.items():
        e = q["event"]
        check(q["layers"] == units[e] and q["presentation_frames"] == len(clock[e]) and
              q["unit_id"] == u and (("@" in u) == (e == lineage.BUTTON)), "production graph drift")
    return clock, recipes, used, table


def routes_after(root, pins, route, events, parts):
    prior, grid = geo.readback(root, pins, bc.rel.OUT, bc.V376, ["ROUTES.csv", "EDIT_PLAN.csv"])
    refs = [q for q in prior if q["family"] == F]
    plan = geo.keyed([q for q in grid if q["family"] == F], "unit")
    cases, = geo.readback(root, pins, lineage.OUT, V389, ["CASES.csv"])
    predecessor = geo.keyed(cases, "unit")
    ordered = sorted(plan, key=lambda u: int(plan[u]["proposed_position"]))
    check(len(refs) == len(route["routes"]) == 162 and set(ordered) == set(parts), "route scope")
    records = []
    for row, q in zip(refs, route["routes"], strict=True):
        seq = q["event_sequence"]
        keys = q["canonical_route_state_sequence"]
        check(row["kind"] == str(q["dirinfo_kind"]) == "112" and row["row"] == str(q["route_index"]) and
              json.loads(row["selectors"]) == q["selector_raw_sequence"] and row["linear_after"] == "True" and
              not row["deferred"] and row["events"].split(">") == seq and row["bound_units"].split(">") == keys,
              "bad route")
        previous = 0
        for j, (e, u, selector) in enumerate(zip(seq, keys, q["selector_raw_sequence"], strict=True)):
            p = int(plan[u]["proposed_position"])
            check(previous < p and ordered[p-1] == u and events[e]["mapped"] == parts[u]["event"],
                  "misplaced event")
            if e == lineage.BUTTON:
                check(j and predecessor[u]["previous"] == seq[j-1] and p == previous+1 and
                      predecessor[u]["route"] == row["row"], "lost button predecessor")
            records.append(dict(row=row["row"], index=j, selector=selector, event=e, unit=u, position=p,
                                previous=seq[j-1] if j else "", following=seq[j+1] if j+1 < len(seq) else ""))
            previous = p
    check(len(records) == 720 and {q["unit"] for q in records} == set(parts) and
          {q["event"] for q in records} == set(events), "incomplete route binding")
    return records


def pending(raw, used, proof, clock, positions):
    seen, first, tails, contexts = {}, {}, [], []
    entries = {q["source"]: q for q in proof}
    check(set(used) == set(raw) == set(entries), "orphan file")
    for k, indices in used.items():
        for j in sorted(indices):
            seen.setdefault(raw[k][j], (k, j))
    missing = set()
    for k in sorted(raw):
        late = sorted(set(range(len(raw[k])))-used[k])
        entries[k].update(sampled=len(used[k]), outside=len(late))
        if late:
            check(late == [60, 61, 62] and len(raw[k]) == 63 and entries[k]["layer"] == 5, "new clipped span")
            missing.add(k)
        for j in late:
            key = raw[k][j]
            first.setdefault(key, (k, j))
            tails.append(dict(source=k, ordinal=j, pair=key, representative=first[key],
                              sampled_peer=seen.get(key, ""), newly_observed=key not in seen))
    for q in positions:
        e, nxt = q["event"], q["following"]
        if len(clock[e]) < 120 or not clock[e][119] or clock[e][119][0][0] not in missing:
            continue
        key = clock[e][119][0][0]
        check(clock[e][119][0][1] == 59 and len(clock[e]) in (120, 498), "not the first pass limit")
        if nxt in SHUTTERS:
            check(len(clock[e]) == 120, "unexpected continuing overlay")
            state = "POSSIBLE_UNDER_SHUTTER"
        elif not nxt:
            check(len(clock[e]) == 498 and all(len(clock[e][j]) == 1 and
                  clock[e][j][0][:3] == (6974, j-18, 1) for j in range(120, 498)), "unknown terminal cover")
            state = "OPAQUE_6974_TO_END"
        else:
            check(len(clock[e]) == 120 and any(entries[k]["layer"] == 5 for k, *_ in clock[nxt][0]),
                  "unknown successor")
            state = "NEW_LAYER_5"
        contexts.append(dict(row=q["row"], event=e, next=nxt, source=key, state=state,
                             tail_sha=bc.fingerprint(raw[key][60:]), actual_display=False))
    check(len(missing) == 36 and len({q["event"] for q in contexts}) == 90 and
          Counter(q["state"] for q in contexts) ==
          {"NEW_LAYER_5": 270, "OPAQUE_6974_TO_END": 18, "POSSIBLE_UNDER_SHUTTER": 18}, "unknown predecessor")
    return tails, contexts, len(seen), len(first), len(set(first)-set(seen))


def build(root, retain=()):
    pins = {}
    scenes, events, hosts, lp, parts, route, other = load(root, pins)
    positions = routes_after(root, pins, route, events, parts)
    raw, images, sources = decode(root, pins, scenes, retain)
    clock, recipes, used, table = schedule(scenes, events, hosts, lp, parts, raw)
    tails, contexts, unique, distinct, unsampled = pending(raw, used, sources, clock, positions)
    check((unique, len(tails), distinct, unsampled) == (5840, 108, 18, 18),
          "unexplained unused frame identity")
    summary = dict(group=GROUP, family=F, routes=162, occurrences=len(positions), events=len(table),
                   isolated_recipes=len({q["recipe"] for q in table}), chapters=len(parts),
                   hosts=len(hosts), bindings=sum(len(s[bc.VISIBLE]) for s in scenes.values()),
                   samples=sum(q["samples"] for q in table), source_ids=len(sources),
                   files=len({q["sha256"] for q in sources}), source_frames=sum(map(len, raw.values())),
                   sampled_pairs=unique, tail_slots=len(tails), tail_pairs=distinct, new_pairs=unsampled,
                   clipped_events=len({q["event"] for q in contexts}), disposition=Counter(q["state"] for q in contexts),
                   visibility_proven=False, approved=False, media_changes=0, review_changes=0)
    tables = dict(EVENTS=table, POSITIONS=positions, TAILS=tails, NEXT_LAYER=contexts, SOURCES=sources)
    return summary, pins, tables, (scenes, hosts, parts, clock, recipes, raw, images, other)


def audit(root):
    summary, pins, tables, _ = build(root)
    return br.speech.previous.policy.outputs(summary, pins, **tables)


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
