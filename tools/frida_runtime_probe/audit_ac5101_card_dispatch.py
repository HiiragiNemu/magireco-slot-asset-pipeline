"""Bind ac5101 card entrances and results, not a playback sequence or a render order assertion."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import struct

import numpy as np

from . import audit_ac5101_transformations as base
from . import audit_slot_native_resolution as hd
from .audit_final_media_history import check, sha

proj, geo, history, audit = base.proj, base.geo, base.history, base.audit
cz, sc, six = base.cz, base.sc, base.six
OUT = "ac5101_card_dispatch_v423_20261213"
V420 = "0B5AFCE97AD7777788271051C78FBDC08EB3B0A81BA7423CBA63391BB225FD8F"
F = base.FAMILY
CUT = 360
LINE = "ac5101_2G_lev_bg_line"
EFFECT = "ac5101_2G_3on_ef"
FLASH = "ac5101_2G_3on_whithflash"
# Request, sound table ID, source samples, last non-zero right edge.
SOUND = {"1513": (7000, 480001, 480001), "1527": (7040, 113103, 110912),
         "1528": (7041, 233510, 231104), "1529": (7042, 292235, 278592)}
# These records carry @TG2 one frame later. This is NOT a start time for the SE.
LATE = {"ac5101_"+i for i in ("006", "023", "036", "037", "038", "039", "040", "041", "042", "043", "044", "045")}


def route_map(rows, events, previous):
    roster = base.cells(rows, events)
    chosen = {x["event"] for x in roster}
    check([x["event"] for x in roster] == [x["event"] for x in previous] and
          all(all(str(v) == old[k] for k, v in x.items()) for x, old in zip(roster, previous, strict=True)),
          "old transformation map drift")
    grid, seen = defaultdict(dict), defaultdict(list)
    for r in rows:
        index, s, e = int(r["row_index"]), int(r["selector_raw"]), r["scene_name"]
        check(not r["resolved_events"] and r["resolved_source_count"] == "0" and
              not any(events[e][k] for k in ("control", "secondary", "overlays")), "extra scene")
        grid[index][s] = e
        seen[e].append((index, s))
    plans = []
    for i in range(45):
        cells = grid[i]
        plans.append(dict(row=i, entry=cells[0], transformation=cells.get(2, ""), result=cells[5]))
    cards = {}
    for event, positions in seen.items():
        pos = sorted(positions)
        s, = {pair[1] for pair in pos}
        keys = "|".join(f"{i}:{sel}" for i, sel in pos)
        check(keys == events[event]["routes"], "route membership drift")
        if s == 2:
            continue
        check(event not in chosen and len(pos) in ((4, 5) if s == 0 else (1, 2)), "wrong reuse count")
        cards[event] = dict(event=event, selector=s, first_row=pos[0][0], cells=keys, uses=len(pos))
    check(Counter((v["selector"], v["uses"]) for v in cards.values()) ==
          {(0, 4): 5, (0, 5): 5, (5, 1): 5, (5, 2): 20} and
          len({(v["entry"], v["result"]) for v in plans}) == 25 and
          len({v["result"] for v in plans}) == 25, "unexpected card choices")
    return plans, sorted(cards.values(), key=lambda x: (x["first_row"], x["selector"]))


def callback(event, selector):
    if selector == 0:
        layout = ((5, 2), (6, 1)) + (() if event == "ac5101_021" else ((22, 0),)) + ((70, 0),)
        return layout, (70, "@TG1", 0)
    check(selector == 5, "not a card selector")
    return ((5, 2), (6, 3)), (6, "@TG2", 21 if event in LATE else 20)


def opacity_span(parameter, gated):
    seq = [proj.tr.opacity(parameter, i) for i in range(CUT)]
    stop = 13 if gated else CUT
    check(parameter["key_count"] == (2 if gated else 0) and
          (not gated or [v["time"] for v in parameter["keys"]] == [12, 13]) and
          seq == [1]*stop+[0]*(CUT-stop), "line opacity changed")
    return stop


def movie_clock(motion, length, loop, once):
    flags = [0, 3 if loop else 2, int(not once)]
    check(motion["flags"] == flags and motion["fields"] == [0, length-1]*3+[-1], "movie key drift")
    seq = cz.br.movie_clock(motion["fields"], flags, length, loop, CUT)
    expected = [i if i < length else None if once else loop+(i-length) % (length-loop) for i in range(CUT)]
    check(seq == expected, "clock disagreement")
    return seq


def intervals(clock, start, end, opacity_end):
    """Run-length encode local source [start,end) as parent [first,end) intervals, preserving every wrap."""
    check(0 <= start < end <= CUT and 0 < opacity_end <= len(clock) == CUT, "out of range")
    runs = []
    for i, j in enumerate(clock[:opacity_end]):
        if j is None or not start <= j < end:
            continue
        if runs and runs[-1][1] == i and runs[-1][2]+i-runs[-1][0] == j-start:
            runs[-1][1] += 1
        else:
            runs.append([i, i+1, j-start])
    return runs


def missing_peer(x, siblings, previous):
    scope, others = proj.dispatch.classify_peers(x, siblings)
    check(scope == previous["peer_scope"] == "SAME_SPAN" and len(others) == 1 and
          others[0] == previous["same_span"] and previous["default_no_primitive"] == "True" and
          previous["runtime_remap"] == "UNOBSERVED" and previous["substitute"] == "False" and
          all(previous[k] == value for k, value in x.items()), "unresolved movie lookup changed")
    return others[0].split(":", 1)[1]


def site_check(slot, order, h, node, child, item, position, record):
    name, raw, pictures, head, digest, delta, motion, status, special = child
    is_result = item["selector"] == 5
    slot_index = slot["index"]
    role, duration, loop, layer = [
        ("base", 120, 0, 5), ("line", 360, 240, 5),
        ("result", 175, 85, 6) if is_result else ("entry", 289, 109, 6),
        ("effect", 142, 82, 6), ("flash", 30, 0, 6)][position]
    gated = is_result and role == "line"
    check((slot_index, order) == (layer, position if position < 2 else position-2) and
          (name == base.BG, name in (LINE, LINE+"_rbw"), name == EFFECT, name == FLASH) ==
          (role == "base", role == "line", role == "effect", role == "flash") and
          (not gated or name == LINE) and len(pictures) == int(h["layers"]) and
          (head["scene_frame_count"], head["scene_loop_frame"], head["frame_rate"]) == (duration, loop, 30) and
          h["frames"] == str(duration) and h["loop"] == str(loop) and h["sha256"] == digest and
          h["calls"] == h["start"] == "0" and not special and status == h["status"] == "STRUCTURAL_KEY" and
          delta == int(h["layout_delta"]) == (20 if gated else 0) and motion["offset"] == int(h["key_offset"]),
          "unexpected parent clock or host")
    check(node["node_flags"] == [0, 1, int(position == 0 or gated)] and record["direct_148"] == "False" and
          record["param_ids"] == "9|11|14|16|19|21" and record["offset"] == node["offset_hex"] and
          record["address"] == h["address"] and record["layers"] == h["layers"], "different dispatch")
    proj.dispatch.resources(raw, head, pictures)
    tr = proj.tr.parent._node_transform(node, instance_offset_frames=0)
    view = [slot["effective_viewport"][s] for s in ("left", "top", "width", "height")]
    _, _, origin = proj.viewport_origin(view, tr["translation"])
    check(view == [128, 0, 1024, 576] and origin == [128, 0] and not slot["initial_enabled"] and
          slot["render_buffer_target"] == 0 and slot["stored_opacity"] == tr["enabled"] == 1 and
          tr["translation"] == tr["anchor_offset"] == [0, 0] and tr["scale"] == [1, 1] and
          tr["rotation_degrees"] == dict(mode="static", value=0) and
          [head["canvas_width"], head["canvas_height"]] == [1024, 576], "unexpected placement")
    p, = [p for p in node["parameters"] if p["parameter_id"] == 19]
    return role, origin, movie_clock(motion, duration, loop, role == "flash"), opacity_span(p, gated)


def site_layers(h, pictures, siblings, context, gaps, catalog, db):
    role, origin, clock, stop = context
    found = geo.keyed(siblings, "element")
    rows = []
    for i, pic in enumerate(pictures):
        x = found.pop(pic["movie_element_id_hex"])
        a, b = int(x["first"]), int(x["end"])
        gain, blend = float(x["opacity"]), int(x["blend"])
        check(pic["authored_reference_index"] == i == pic["movie_element_id"]-0x70000000 and
              pic["movie_media_reference"] == pic["authored_layer_reference"] == x["source"]+".dgm" and
              pic["opacity"] == gain and pic["authored_blend_enum"] == blend and
              pic["effective_renderer_state"] == {0: 1, 2: 3, 13: 7}[blend] and
              pic["start_frame"] == a and pic["end_frame_inclusive"]+1 == b and
              pic["layer_extra_xy"] == [1, 0] and pic["layer_user_value"] == 0 and
              proj.rectangle(pic, origin)[1] == [0, 0, 416, 232], "changed Z2D media or geometry")
        miss = cz.lookup.classify(x, catalog) == "DEFAULT_EXACT_NAME_MISS"
        peer = ""
        runs = intervals(clock, a, b, stop)
        if miss:
            check(role in ("entry", "result") and blend == 2, "changed default miss")
            peer = missing_peer(x, siblings, gaps.pop((x["event"], h["host"], x["element"])))
        else:
            asset = db[x["identity"]]
            check(asset["name"] == x["source"] and int(x["source_frames"]) == int(asset["frames"]) == b-a and
                  (x["width"], x["height"]) == ("416", "232") and gain == 1 and
                  blend == {"effect": 2, "line": 13}.get(role, 0), "unverified layer")
        rows.append(dict(event=x["event"], role=role, host=h["host"], element=x["element"], ordinal=i,
                         source=x["source"], identity=x["identity"], first=a, end=b, blend=blend,
                         renderer=pic["effective_renderer_state"], opacity=gain, nonzero_stop=stop,
                         default_runs=[] if miss else runs, peer_not_substitute=peer, default_skip=miss))
    check(not found and [sum(row["first"] <= t < row["end"] for row in rows if not row["default_skip"])
                         for t in range(int(h["frames"]))] == [1]*int(h["frames"]), "gap or overlap")
    return rows


def bind(item, cut, hh, layers, env):
    assets, slots, movies, gaps, catalog, db = env
    packed, states, names = assets
    event = item["event"]
    a = int(cut["address"], 16)
    raw = packed["gdb"][a:a+8+struct.unpack_from("<I", packed["gdb"], a+4)[0]]
    check(cut["cut"] == cut["scene"] == event and sha(raw) == cut["sha256"] and cut["role"] == "primary" and
          cut["cut_offset"] == "0" and int(cut["cut_frames"]) == CUT, "changed parent")
    layout, signal = callback(event, item["selector"])
    tree = proj.hierarchy(raw, event, CUT, slots, hh, layout=layout, signal=signal)
    kids = {z[0]: z for z in sc.site_rows(raw, names, packed["z2d"], packed["z2d_add"], states, {})}
    check(kids.keys() == hh.keys() == {q["host"] for q in layers}, "missing host")
    item.update(address=cut["address"], cut_sha256=sha(raw), cut_frames=CUT, signal_slot=signal[0],
                callSign=signal[1], signal_frame=signal[2], receiver_observed=False)
    result, nodes = [], []
    for pos, (slot, order, h, nd, ref) in enumerate(tree):
        name = h["host"]
        child = kids[name]
        record = movies.pop((event, name))
        context = site_check(slot, order, h, nd, child, item, pos, record)
        rows = site_layers(h, child[2], [x for x in layers if x["host"] == name], context, gaps, catalog, db)
        check(sum(x["default_skip"] for x in rows) == int(record["missing"]), "wrong missing count")
        result.extend(rows)
        role, _, seq, stop = context
        nodes.append(dict(event=event, slot=slot["index"], order=order, role=role, reference=ref,
                          name=name, digest=child[4], key_offset=h["key_offset"], frames=h["frames"], loop=h["loop"],
                          flags=h["flags"], opacity_end=stop, clock_sha256=sha(history.json_bytes(seq))))
    return result, nodes


def sound_binding(event, info, label, detail, component, parent, leaf):
    k = component["request"]
    code = SOUND[k][0]
    check(info["key"] == label["event_key"] == detail["event_key"] == component["event_key"] and
          info["event"] == label["main_animations"] == detail["primary_animation"] == component["event"] == event and
          int(label["event_index"])+1 == int(info["info"]) and not label["overlays"] and
          label["control_commands"] == "[]" and not label["subtitle_texts"] and not detail["subtitle_text"] and
          label["audio_component_count"] == label["sound_count"] == parent["reqdata_count"] == "1" and
          parent["marker_count"] == leaf["marker_count"] == label["marker_count"] == "0" and
          detail["parent_sound_order"] == component["start_ms"] == detail["start_ms"] == "0" and
          k == detail["leaf_request_id"] == component["parent_request"] == detail["parent_request_id"] ==
          label["sound_request_ids"] == parent["request_id"] == leaf["request_id"] == leaf["reqdata_ref_id_a"] and
          leaf["reqdata_ref_id_b"] == "4294967295" and component["bus"] == "SE" and
          label["sound_codes"] == str(code) == component["sound_id"] == detail["leaf_sound_code"] and
          parent["code_name"] == leaf["code_name"] == detail["leaf_code_name"] == str(code)+"_"+label["sound_labels"]
          and detail["smz_media"] == leaf["smz_media"] == parent["first_smz_media"] and
          detail["ogg_name"] == component["ogg_name"] == label["ogg_names"] and
          not leaf["fade_extra_hex"] and not leaf["ducking_extra_hex"] and
          [int(leaf[f"u32_{i:02}"]) for i in range(10)] == [2, 0, 1, 0, 0, 1, *([16777472]*4)],
          "not one direct event SE")
    return k


def audio(root, pins, binary, direct, table, events, cards):
    components, oggs, report = geo.readback(root, pins, six.COVER, six.V342,
        ["EVENT_COMPONENTS.csv", "OGG_SOURCES.json", "SUMMARY.json"])
    chosen = {x["event"] for x in cards}
    current = geo.keyed([x for x in components if x["event"] in chosen], "event")
    labels, details = [geo.keyed([x for x in table(k, report["inputs"]) if x["root"] == F and
                                  x["primary_animation"] in chosen], "primary_animation")
                       for k in ("events", "components")]
    requests = geo.keyed([x for x in table("requests") if x["request_id"] in SOUND], "request_id")
    req = Path(direct["inputs"]["requests"]["path"]).with_name("sound_request_struct_reqdata.csv")
    refs = geo.keyed([x for x in geo.pinned(pins, req, base.prior.REQDATA) if x["request_id"] in SOUND], "request_id")
    codes = {x[0] for x in SOUND.values()}
    build, buses = six.limit.mix.read_sound_divide_values(binary, codes)
    check(build == "a1aceffc5be1f2380cdcd9af4d8f9764ac2bf40b" and buses == dict.fromkeys(codes, 1),
          "changed effect bus")
    leaves = {}
    for row in cards:
        e = row["event"]
        k = current[e]["request"]
        sound_binding(e, events[e], labels[e], details[e], current[e], requests[k], refs[k])
        check((k == "1513") == (row["selector"] == 0) and (row["selector"] == 0 or
              row["uses"] == (1 if k == "1527" else 2)), "unexpected effect reuse")
        name = current[e]["ogg_name"]
        check(leaves.setdefault(k, name) == name, "conflicting effects")
        row.update(request=k, label=labels[e]["sound_labels"], se_start_sample=0)
    check(Counter(q["request"] for q in cards) == {"1513": 10, "1527": 5, "1528": 10, "1529": 10},
          "effect count drift")
    result = []
    for k, (code, count, edge) in SOUND.items():
        src = oggs[leaves[k]]
        path = Path(src["path"])
        history.link(pins, path, src["sha256"])
        wave = six.limit.audio(path)
        check(path.name == leaves[k] and len(wave) == src["samples_48000"] == count ==
              sc.cb.base.ogg_samples(path.read_bytes()) <= CUT*base.SPF and wave.shape == (count, 2)
              and np.isfinite(wave).all() and np.any(wave[edge-1]) and not np.any(wave[edge:]), "tail drift")
        info = base.prior.vorbis.independent_decode(k, path, count, wave)
        result.append(dict(**info, sha256=src["sha256"], sound=code, bus="SE", peak=float(np.abs(wave).max()),
                           signal_end=edge, padding=CUT*base.SPF-count))
    return result


def external(layers, assets, inventory, other):
    """Cross-family ownership is not an instruction to append or to upscale a layer."""
    relevant = [x for x in layers if x["family"] != F and x["source"].startswith(F+"_")]
    known = {x["identity"] for x in inventory if x["identity"]}
    unused = {x["identity"] for x in other}
    check(len(known) == 88 and len(unused) == 2 and not known.intersection(unused) and
          all(assets[x["identity"]]["raw_sha256"] == x["sha256"] for x in other) and
          known | unused == assets.keys() and {x["family"] for x in relevant} == {"ac5001"} and
          Counter(x["identity"] for x in relevant) ==
          {"patch:53": 35, "patch:127": 36, "patch:128": 36, "patch:143": 36} and
          {x["identity"] for x in relevant} & (assets.keys()-known) == unused, "unexplained source ownership")
    rows = []
    for x in relevant:
        i = x["identity"]
        check((x["width"], x["height"]) == (("512", "416") if i == "patch:143" else ("416", "232")) and
              (i == "patch:143" or assets[i]["name"] == x["source"]), "wrong scope")
        rows.append(dict(**x, ac5101_416_scope="OTHER_SIZE" if i not in assets else
                         "SHARED" if i in known else "EXTERNAL_ONLY", append_to_cards=False))
    return rows


def examine(root):
    pins = {}
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    def table(k, inputs=direct["inputs"]):
        ref = inputs[k]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    def local(rows):
        return [r for r in rows if r["family"] == F]
    old, prev, other = geo.readback(root, pins, base.OUT, V420, ["CHAPTERS.csv", "SCOPE.csv", "UNPLACED.csv"])
    cuts, hosts, events, extra = geo.readback(root, pins, sc.OUT, cz.V320,
                                            ["CUTS.csv", "HOSTS.csv", "EVENTS.csv", "SECONDARY.csv"])
    cuts, events = geo.keyed(local(cuts), "event"), geo.keyed(local(events), "event")
    routes, cards = route_map([x for x in table("routes") if x["kind"] == "141" or x["base_name"] == F], events, old)
    chosen = {x["event"] for x in cards}
    check(chosen == {x["event"] for x in prev if x["scope"] != "TRANSFORMATION"} and
          set(cuts) == set(events) and not local(extra) and not local(direct["callbacks"]), "scope shifted")
    layers, db, _ = audit.sources(root, pins)
    db = {i: q for i, q in db.items() if q["owner"] == F}
    check(base.coverage(local(layers), db, events, set(events)-chosen) == (prev, other), "v420 roster drift")
    cross = external(layers, db, local(layers), other)
    missing, refs = geo.readback(root, pins, proj.dispatch.OUT, proj.V403, ["MISSES.csv", "HOSTS.csv"])
    gaps = {(x["event"], x["host"], x["element"]): x for x in local(missing)}
    movies = {(x["event"], x["host"]): x for x in local(refs) if x["event"] in chosen}
    check(len(gaps) == len(local(missing)) == 60 and len(movies) == 155 and
          not {r["z2d_name"] for r in table("callbacks")}.intersection(name for e, name in movies),
          "different dispatch or callback")
    binary, traversal = geo.native(root, pins)
    proof = traversal + proj.dispatch.native(binary) + proj.tr.float_clock(binary) + proj.native(binary)
    catalog = geo.keyed(geo.pinned(pins, root/hd.CAT, sc.CATALOG), "official_name")
    names, _ = cz.sb.media.extract_filename_table(binary)
    check(len(names) == len(catalog) == 7801 and all(int(catalog[n]["global_index"]) == i
          for i, n in enumerate(names)), "compiled media table")
    assets = geo.archives(root, pins, binary)
    g = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                   "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    fresh, _ = proj.gdp.build_report(binary=binary, apk=Path(direct["apk"]))
    slots = {tuple(x["hash_words"]): x for x in g["project"]["layers"]}
    check(fresh == g and len(slots) == 105, "project changed")
    sites, rows = [], []
    for item in cards:
        e = item["event"]
        hh = geo.keyed([x for x in hosts if x["event"] == e], "host")
        result, nodes = bind(item, cuts[e], hh, [x for x in layers if x["event"] == e],
                             (assets, slots, movies, gaps, catalog, db))
        rows.extend(result)
        sites.extend(nodes)
    sound = audio(root, pins, binary, direct, table, events, cards)
    by_name = defaultdict(set)
    for row in rows:
        if row["default_skip"]:
            by_name[row["source"]].add(row["peer_not_substitute"])
    ids = {x["identity"] for x in rows if x["identity"]}
    signal_times = Counter(x["signal_frame"] for x in cards)
    states = Counter(x["renderer"] for x in rows if x["identity"])
    check(not gaps and not movies and len(rows) == 310 and len(ids) == 68 and len(sites) == 155 and
          states == {1: 130, 3: 50, 7: 70} and signal_times == {0: 10, 20: 13, 21: 12} and
          sorted(map(len, by_name.values())) == [5, 5, 10, 10, 10, 10] and
          sum(bool(x["identity"]) and not x["default_runs"] for x in rows) == 25, "wrong card totals")
    summary = dict(family=F, native_checks=len(proof), dirinfo_rows=len(routes), card_cells=sum(x["uses"] for x in cards),
                   events=len(cards), entries=10, results=25, separate_transformations=len(old), hosts=len(sites),
                   parent_signals=signal_times, z2d_sound_calls=0, se_events=len(cards), se_files=len(sound),
                   raw_audio_peak=max(x["peak"] for x in sound), voice_requests=0, bgm_requests=0,
                   authored_layers=len(rows),
                   bound_renderer_states=states, unique_mapped_sources=len(ids), default_name_misses=60,
                   peers_not_aliases={k: len(v) for k, v in by_name.items()}, zero_opacity_whole_lp=25,
                   external_only_416_events=sorted({x["event"] for x in cross if x["ac5101_416_scope"] == "EXTERNAL_ONLY"}),
                   cross_family_refs=len(cross), runtime_observed=False, default_schedule_only=True, approved=False,
                   review_changes=0, media_changes=0, blockers="callSign receiver, optional remap, state 7 shader, color/alpha coverage")
    return cz.br.speech.previous.policy.outputs(summary, pins, DIRINFO=routes, CARDS=cards, HOSTS=sites, LAYERS=rows,
                                                SOUND=sound, OTHER_SCENES=cross, NATIVE=proof)


def run(root, mode):
    folder, out = root/OUT, examine(root)
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "different results")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
