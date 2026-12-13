"""Audit the four original ac2001/2002 challenge cuts, not a title-render permit."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct
import subprocess
from zipfile import ZipFile

import numpy as np

from . import audit_native416_archive_index as arc
from . import audit_native416_movie_lookup as lookup
from . import audit_native416_source_bindings as sb
from . import audit_ac4901_layer_inventory as inv
from .audit_final_media_history import check, sha

geo, br, history, old = inv.geo, inv.br, inv.history, inv.old
sc, gd, cb = arc.sc, arc.gd, arc.sc.cb
OUT = "native416_challenge_layers_v395_20261213"
V320 = "98471737118648D1548099B7599E5C4BCD93FDD22DA79BD40E497B705D8CC436"
V342 = "29E08BB8D6F46FCE6E808BDBEF3D1D8AACEDCBA1AB98E41A54CAC2061BC4CCF8"
V345 = "86A377EB2240704DA1CDB6E8DE6170E3B001C28A87B71BC291AE6262DB3BDA50"
V353 = "68C758BDEDDFA9F07AC18B0E84BFD4B53481EF371B66B66C05AB4196C1E50677"
FAMILIES = {"ac2001", "ac2002"}
HELD = "ac2001_cz1_magia_challenge_taiki"


def narrow(rows):
    return [x for x in rows if x["family"] in FAMILIES]


def packet_pairs(raw, frames):
    streams, _ = old.elementary(raw, frames)
    def planes(name):
        decoded = subprocess.check_output([*old.FF, "-xerror", "-f", "mpegvideo", "-i", "pipe:0",
                                           "-fps_mode", "passthrough", "-pix_fmt", "yuv420p",
                                           "-f", "rawvideo", "-"], input=streams[name], timeout=45)
        return np.frombuffer(decoded, np.uint8).reshape(frames, 416*232*3//2)
    color, alpha = planes(b"@SFV"), planes(b"@ALP")[:, :416*232]
    keys = [sha((sha(x)+sha(y)).encode("ascii")) for x, y in zip(color, alpha, strict=True)]
    return keys, int((alpha.min(axis=1) == 255).sum()), int((alpha.max(axis=1) == 0).sum())


def movies(root, pins, binary, stems, data, states):
    plan = geo.pinned(pins, sb.PLAN, sb.PLAN_SHA)
    catalog = geo.pinned(pins, root/"native416_static_source_universe_v219r5_20260824"/
                         "ALL_COMPILED_CRI_MEDIA_PROBES.csv", sc.CATALOG)
    rows = geo.pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", sc.BINDINGS)
    names, _ = sb.media.extract_filename_table(binary)
    official = geo.keyed(catalog, "official_name")
    check(len(names) == len(catalog) == 7801 and len(rows) == 3040 and
          all(names[int(x["global_index"])] == x["official_name"] for x in catalog), "name table drift")
    control = [x for x in rows if x["owner"] in FAMILIES]
    check(len(control) == 8 and {x["name"] for x in control} ==
          {x["official_name"] for x in catalog if x["group"] in FAMILIES}, "changed owner")
    index, path = plan["inputs"]["index"], Path(plan["cri"])
    history.link(pins, Path(index["path"]), index["sha256"])
    offsets = sb.media.cri.read_offsets(path, Path(index["path"]))
    records, pairs = [], {}
    with path.open("rb") as fh:
        for q in control:
            name = q["name"]
            entry = official[name]
            k, n = int(entry["package_index"]), int(entry["frame_count"])
            start, end = sb.media.cri.slice_bounds(offsets, k)
            check(entry["package"] == "main" and q["identity"] == f"main:{k}" and
                  q["frames"] == str(n) and (entry["width"], entry["height"], entry["frame_rate"]) ==
                  ("416", "232", "30/1") and (start, end-start) == (int(q["offset"]), int(q["size"])),
                  "wrong media or package")
            fh.seek(start)
            raw = fh.read(end-start)
            check(len(raw) == end-start and all(q[a] == b for a, b in sb.fingerprint(raw).items()),
                  "changed raw source")
            keys, opaque, clear = packet_pairs(raw, n)
            pairs[name] = keys
            records.append(dict(name=name, identity=q["identity"], path=str(path), first=start, end=end,
                                raw_sha256=sha(raw), frames=n, opaque=opaque, clear=clear,
                                distinct=len(set(keys)), pairs=inv.bc.fingerprint(keys)))
    pos = stems[HELD]
    lo, hi = struct.unpack_from("<II", data["z2d_add"], 4*pos)
    blob = data["z2d"][lo:hi]
    header = sc.mv.parse_z2d_header(blob)
    layers, _ = sc.movie_layers(blob, states, header, sha(blob))
    z, = layers
    check(header["filename"] == HELD+".z2d" and header["scene_frame_count"] == 201 and
          z["movie_media_reference"] == HELD+".dgm" and z["start_frame"] == 0 and
          z["end_frame_inclusive"] == 200 and len(set(pairs[HELD])) == len(pairs[HELD]) == 201 and
          not set(pairs[HELD]).intersection(p for k, v in pairs.items() if k != HELD for p in v),
          "orphan no longer distinct")
    return records, pairs, official, dict(name=HELD, host_index=pos, z2d_sha=sha(blob), frames=201)


def classify_motion(header, key, duration):
    n = header["scene_frame_count"]
    a = key["fields"][0]
    end = a+n
    check(header["scene_loop_frame"] == 0 and key["fields"] == [a, end-1, a, end-1, a, end-1, -1] and
          0 <= a < duration and n > 0, "unclassified schedule")
    if key["flags"] == [0, 3, 0]:
        return "MODE3_ZERO_LOOP_UNRESOLVED", []
    check(key["flags"] in ([0, 2, 1], [0, 2, 0]), "unclassified motion")
    seq = br.movie_clock(key["fields"], key["flags"], n, 0, duration)
    return "CONDITIONAL_MODE2", [i for i in seq if i is not None]


def paint_sites(cuts, stems, data, states, hosts, layers, catalog, movie_map):
    lookup_layers = {(x["event"], x["host"], x["element"]): x for x in layers}
    check(len(layers) == len(lookup_layers) == 18, "nonunique layers")
    bindings = {(x["event"], x["host"]): x for x in hosts}
    actions, results, cache, calls, sampled = [], [], {}, {}, defaultdict(set)
    for event, cut, blob in cuts:
        duration = cut["frame_count"]
        for host, raw, children, header, digest, _, key, status, special in sc.site_rows(
                blob, stems, data["z2d"], data["z2d_add"], states, cache):
            q = bindings.pop((event, host))
            check(q["sha256"] == digest and status == q["status"] == "STRUCTURAL_KEY" and
                  key["fields"] == json.loads(q["fields"]) and key["flags"] == json.loads(q["flags"]) and
                  int(q["layers"]) == len(children) and not special, "different parent site")
            if int(q["calls"]):
                check(not children and event not in calls and q["calls"] == "1", "ambiguous caption")
                calls[event] = (host, raw, key)
            mode, seq = classify_motion(header, key, duration)
            a, n = key["fields"][0], header["scene_frame_count"]
            actions.append(dict(event=event, host=host, digest=digest, flags=key["flags"], cut=duration, start=a,
                                authored_end=a+n, mode=mode, projected_ticks=len(seq) if seq else "",
                                repeated=len(seq)-len(set(seq)) if seq else "",
                                inside_first_pass=min(duration-a, n), disposition="UNVERIFIED_PRESENTATION"))
            for z in children:
                layer = lookup_layers.pop((event, host, z["movie_element_id_hex"]))
                name = z["movie_media_reference"].removesuffix(".dgm")
                hit = lookup.classify(layer, catalog)
                check(z["start_frame"] == 0 and z["end_frame_inclusive"]+1 == n and
                      layer["source"] == name and int(layer["first"]) == a and int(layer["end"]) == a+n and
                      int(layer["blend"]) == z["authored_blend_enum"] and float(layer["opacity"]) == z["opacity"],
                      "unsupported sub-layer timing")
                if name in catalog:
                    check(name in movie_map and len(movie_map[name]) == n, "changed display range")
                    sampled[name].update(seq)
                results.append(dict(event=event, host=host, element=layer["element"], movie=name,
                                    identity=layer["identity"], state=z["effective_renderer_state"],
                                    opacity=z["opacity"], mode=mode, lookup=hit, first=a, end=a+n,
                                    within_cut=min(duration, a+n)-a, outside_cut=max(0, a+n-duration),
                                    rendered=False))
    check(not bindings and not lookup_layers and len(calls) == 2 and set(movie_map)-sampled.keys() == {HELD},
          "unbound host or source")
    return actions, results, calls, sampled


def titles(events, direct, calls, components, oggs, timeline, binary, pins):
    def get(k):
        ref = direct["inputs"][k]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    hosts = [c[0] for c in calls.values()]
    callbacks = geo.keyed([x for x in get("callbacks") if x["z2d_name"] in hosts], "z2d_name")
    requests = geo.keyed(get("requests"), "request_id")
    _, buses = cb.read_sound_divide_values(binary, {5500, 5501, 15576, 26087})
    voices = geo.keyed(narrow(direct["callbacks"]), "event")
    components = geo.keyed(narrow(components), "event")
    check(set(components) == set(voices) == set(calls), "changed title or component")
    records = []
    for e, ev in events.items():
        base = timeline[ev["key"]]
        if e not in calls:
            check(base["audio_component_count"] == base["sound_count"] == "0", "unexpected waiting cue")
            continue
        host, blob, key = calls[e]
        c, v, sound = callbacks[host], voices[e], components[e]
        q = str(cb.base.callback_id(blob, c))
        expected = direct["chunks"][host]
        check(sha(blob) == expected["sha256"] and q == expected["request"] == str(v["request"]) and
              v["motion"] == key and v["predicted_frame"] == key["fields"][0] and
              c["exec_frame"] == "0" and c["smz_media"] == requests[q]["first_smz_media"] and
              c["sound_code_name"] == requests[q]["code_name"] and key["flags"] == [0, 2, 0],
              "child-local cue not bound")
        check(sound["event_key"] == ev["key"] and sound["request"] == sound["parent_request"] ==
              base["sound_request_ids"] and sound["sound_id"] == base["sound_codes"] and
              sound["start_ms"] == "0" and base["audio_component_count"] == "1", "different SE")
        for req, sid, start, kind, entry in (
                (q, int(c["sound_resource_id"]), key["fields"][0], "VOICE", direct["sources"][q]),
                (sound["request"], int(sound["sound_id"]), 0, "SE", oggs[sound["ogg_name"]])):
            p = Path(entry["path"])
            history.link(pins, p, entry["sha256"])
            samples = cb.base.ogg_samples(p.read_bytes())
            req_row = requests[req]
            check(cb.VOLUME_BUS[buses[sid]] == kind and req_row["code_name"].startswith(str(sid)+"_") and
                  req_row["reqdata_count"] == req_row["reqdata_media_count"] == "1" and
                  samples == entry.get("samples", entry.get("samples_48000")) and
                  p.name == (c["ogg_name"] if kind == "VOICE" else sound["ogg_name"]),
                  "bus, source or duration drift")
            records.append(dict(event=e, request=req, sound=sid, code=req_row["code_name"], bus=kind,
                                host=host if kind == "VOICE" else "", predicted_frame=start, samples=samples,
                                end_exclusive=start*1600+samples, sha256=entry["sha256"],
                                title_key_end=key["fields"][1]+1 if kind == "VOICE" else "",
                                playback_verified=False, approved=False))
    check({(x["request"], x["predicted_frame"]) for x in records} ==
          {("2818", 36), ("8085", 45), ("1236", 0), ("1237", 0)}, "cue set")
    return records


def audit(root):
    pins = {}
    events, hosts, layers = geo.readback(root, pins, sc.OUT, V320, ["EVENTS.csv", "HOSTS.csv", "LAYERS.csv"])
    main, no_direct = geo.readback(root, pins, arc.OUT, V345, ["MAIN.csv", "NO_DIRECT_MAIN.csv"])
    gaps, = geo.readback(root, pins, lookup.OUT, V353, ["MISSING_NAMES.csv"])
    baseline, comps, oggs = geo.readback(root, pins, "native416_review_coverage_v342_20261213",
                                         V342, ["SUMMARY.json", "EVENT_COMPONENTS.csv", "OGG_SOURCES.json"])
    refs = baseline["inputs"]
    binary = Path(refs["binary"]["path"])
    history.link(pins, binary, refs["binary"]["sha256"])
    _, states, _ = sc.mv.validate_exact_binary(binary)
    check(len(lookup.native(binary)) == 57, "different name lookup")
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    with ZipFile(direct["apk"]) as pkg:
        data = {k: pkg.read("assets/"+k+".bin") for k in direct["members"]}
    check({k: sha(v) for k, v in data.items()} == direct["members"], "package drift")
    routes, timeline = [geo.pinned(pins, Path(refs[k]["path"]), refs[k]["sha256"]) for k in ("routes", "events")]
    kinds, total = arc.native_tables(binary, routes)
    check(total == 122028 and kinds[63:65] == ["ac2001", "ac2002"], "challenge route scope")
    actual = sc.routed_events(routes, timeline, FAMILIES)
    by = geo.keyed(narrow(events), "event")
    main = geo.keyed(narrow(main), "scene")
    check(len(actual) == 4 and set(actual) == set(by) == set(main) and
          all(all(str(v) == by[e][k] for k, v in x.items()) and x["routes"] in ("0:0", "1:0") and
              not (x["secondary"] or x["overlays"] or x["control"]) for e, x in actual.items()),
          "aliases or external cuts changed")
    names = gd.read_scene_group_names(binary)
    stems = {n:i for i, n in enumerate(cb.z2.read_native_relative_name_table(
        binary, cb.z2.NAME_TABLE_OFFSET, cb.z2.NAME_COUNT))}
    check(set(stems) >= {HELD} and len(stems) == cb.z2.NAME_COUNT, "nonunique host filename")
    starts = struct.unpack("<292I", data["gdb_add"])
    indices = gd.archive_indices(names, gd.read_gdb_archive_names(binary), starts, data["gdb"])
    cuts, aux = [], []
    for item, role, scene, delay, rec, address, blob in sc.cut_groups(
            names, starts, data["gdb"], actual, FAMILIES, aux, archive_indices=indices):
        check(role == "primary" and delay == 0 and main[scene]["cut_sha256"] == sha(blob) and
              main[scene]["event_key"] == item["key"] and int(main[scene]["byte_position"], 16) == address and
              int(main[scene]["frames"]) == rec["frame_count"], "different group cut")
        cuts.append((scene, rec, blob))
    check(not aux and len(cuts) == 4, "unbound cut")
    records, pairs, catalog, orphan = movies(root, pins, binary, stems, data, states)
    actions, bindings, calls, sampled = paint_sites(cuts, stems, data, states, narrow(hosts), narrow(layers),
                                                    catalog, pairs)
    misses = [(x["event"], x["host"], x["element"], x["movie"]) for x in bindings if not x["identity"]]
    check(len(misses) == 7 and sorted(misses) ==
          sorted((x["event"], x["host"], x["element"], x["source"]) for x in narrow(gaps)),
          "missing name drift")
    key = (HELD+".z2d\0").encode("ascii")
    i = indices["ac2001"]
    group = data["gdb"][starts[i]:starts[i+1]]
    type1, = [x for x in gd.parse_group_chunk(group)["records"] if x["record_type"] == 1]
    declaration = group[type1["offset"]:type1["offset"]+type1["total_size"]]
    check(declaration.count(key) == data["gdb"].count(key) == data["z2d"].count(key) == 1 and
          [x["identity"] for x in no_direct if x["owner"] in FAMILIES] == ["main:3037"], "new usage")
    orphan.update(declared=True, direct=False, extra_literal_z2d_references=0, keep=True, production=False)
    audio = titles(actual, direct, calls, comps, oggs, geo.keyed(timeline, "event_key"), binary, pins)
    totals = Counter(q["mode"] for q in actions)
    unverified = {x["movie"] for x in bindings if x["mode"] == "MODE3_ZERO_LOOP_UNRESOLVED"}
    for x in records:
        name = x["name"]
        n = len(sampled.get(name, ()))
        check(sampled.get(name, set()) == set(range(n)), "unclassified gaps")
        x.update(mode2_positions=n, direct=name in sampled, outside_mode2=x["frames"]-n,
                 hold="DECLARATION_ONLY" if name == HELD else "UNKNOWN_MODE" if name in unverified
                 else "CHECK_CLIPPED_TAIL" if n < x["frames"] else "PRESENTATION_UNVERIFIED")
    tail, = [x for x in records if x["hold"] == "CHECK_CLIPPED_TAIL"]
    check((tail["identity"], tail["mode2_positions"], tail["outside_mode2"]) == ("main:3036", 103, 71) and
          [(x["identity"], x["outside_mode2"]) for x in records if x["hold"] == "UNKNOWN_MODE"] ==
          [("main:3040", 346)], "motion gaps changed")
    unique = {p for seq in pairs.values() for p in seq}
    check(len(unique) == 1335 and totals == {"CONDITIONAL_MODE2": 11, "MODE3_ZERO_LOOP_UNRESOLVED": 1},
          "changed packet or motion census")
    summary = dict(families=2, routes=4, independent_rows=True, hosts=len(actions), layers=len(bindings),
                   exact_hits=len(bindings)-len(misses), name_misses=len(misses), miss_names=len({x[-1] for x in misses}),
                   sources=len(pairs), source_positions=sum(map(len, pairs.values())), distinct_pairs=len(unique),
                   mode2_projected_positions=sum(map(len, sampled.values())), declaration_only=201,
                   blocked_zero_loop=346, outside_both_cuts=71, predicted_cues=len(audio), no_bgm_ready=False,
                   review_changes=0, approved=False, media_changes=0)
    return br.speech.previous.policy.outputs(summary, pins, SOURCES=records, ORPHAN=[orphan], CALLS=audio,
                                             HOSTS=actions, LAYERS=bindings)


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
