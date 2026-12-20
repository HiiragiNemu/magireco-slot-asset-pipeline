"""ac5102 selection, visual layers and sound coverage. Not a runtime schedule or a render plan."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct

from . import audit_native416_instance_bindings as binding
from .audit_final_media_history import check, sha

geo, base = binding.geo, binding.base
proj = base.proj
F = "ac5102"
OUT = "ac5102_selection_audit_v452_20261216"
MASKS = {(0, 2, 4, 7): 120, (0, 4, 7): 40, (0, 2, 4): 10, (0, 4): 10}


def digest(obj):
    return sha(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode())


def grouped(rows, field="event"):
    result = defaultdict(list)
    for x in rows:
        result[x[field]].append(x)
    return result


def selectors(rows, events):
    # resolved_source_count is the old archive lookup. A zero is NOT a missing EventInfo.
    matrix, positions = defaultdict(dict), defaultdict(list)
    for x in rows:
        name = x["scene_name"]
        row, col = int(x["row_index"]), int(x["selector_raw"])
        ev = events[name]
        check(0 <= row < 180 and col in (0, 2, 4, 7) and col not in matrix[row] and
              col+1 == int(x["selector_1based"]) and x["base_name"] == ev["family"] == F and
              x["kind"] == ev["kind"] == "142" and x["route_status"] == "ok" and
              (x["resolved_source_count"], x["resolved_events"]) in (("0", ""), ("1", name)) and
              x["event_info_index"] == ev["info"] and x["code_ascii_le"] == ev["key"] and
              x["code_hex"] == ev["code"] and not any(ev[k] for k in ("secondary", "overlays", "control")),
              "unbound or duplicate selector")
        matrix[row][col] = name
        positions[name].append((row, col))
    check(set(positions) == set(events) and set(matrix) == set(range(180)) and
          Counter(tuple(sorted(group)) for group in matrix.values()) == MASKS, "selection population")
    for name, visits in positions.items():
        check(len({c for _, c in visits}) == 1 and
              "|".join(f"{r}:{c}" for r, c in sorted(visits)) == events[name]["routes"], "event positions")
    return matrix, {k: v[0][1] for k, v in positions.items()}


def signal_block(label, frame):
    # Family-local whitelist; no changes to the other families' callback readers.
    check((label == "@TA1" and frame == 0) or (label == "@MCB" and frame in (9, 13, 14)), "signal scope")
    return (struct.pack("<i", 40) + b"\x09Callback\0\0\0" + bytes.fromhex("3b083a39855a27a8") +
            struct.pack("<9i5Ifi", -1, -1, 0, 0, 0, 256, 0, 1, 0, 5, 0x90052, 0, 0, 1, frame, 0) +
            b"\x09callSign\0\0\0" + bytes.fromhex("253af8c01d7ca478") + struct.pack("<ii", 1, 2) +
            b"\x05" + label.encode("ascii") + bytes(3))


def tree(raw, event, frames, col, hosts, slots, table):
    rd = proj.nodes.Reader(raw, 0)
    check(rd.fixed(4) == b"GDB\x03" and rd.u32()+8 == len(raw), "type3 size")
    rd.fixed(8)  # event-specific name hash, bound by the complete Type3 digest
    check((rd.i32(), rd.i32(), rd.i32(), rd.string255()) == (frames, 0, frames-1, event), "scene clock")
    n = rd.i32()
    check(n == len(hosts) <= 5, "unexpected host count")
    ids = [rd.i32() for _ in range(n)]
    check(rd.i32() == n and ids == [rd.i32() for _ in range(n)] and len(set(ids)) == n, "host tables")
    total = rd.i32()
    check(struct.unpack("<9i", rd.fixed(36)) == (0, 2, 0, -1, -1, 0, 0, 0, 256), "root transform")
    count = rd.i32()
    check(1 <= count <= 5 and rd.fixed(8) == bytes(8), "scope count")
    parts, used, shape, callback = [], [], [], None
    for i in range(count):
        label, pair, blocks = proj.container(rd, 38)
        slot = slots[pair]
        k = slot["index"]
        check(k in (5, 9, 31, 35, 47, 70) and slot["name"] == label and
              blocks == 1+int(k == 70) and (not shape or k > shape[-1][0]), "slot binding")
        children = struct.unpack_from("<I", raw, rd.offset+48)[0]
        check(proj.container(rd, 8, empty_2d=children == 0) == ("2DLayer", (3730981313, 4199595419), children),
              "2D container")
        shape.append((k, children))
        for order in range(children):
            pos = rd.offset
            rd.i32()
            filename = rd.string255()
            name = filename.removesuffix(".z2d")
            node = proj.nodes.parse_node(raw, filename, allow_keyed_float=True)
            h = hosts[name]
            check(filename == name+".z2d" and int(node["offset_hex"], 16) == pos and
                  node["node_flags"] in ([0, 1, 0], [0, 1, 1]) and node["secondary_index"] == -1 and
                  node["node_hash"] == [0, 0] and node["secondary_name"] == "", "instance")
            proj.dispatch.validate_node(node, raw, h)
            rd.offset = int(h["key_offset"])+32
            idx = rd.i32()
            check(idx in ids and 0 <= idx < len(table) and table[idx] == name, "resource slot")
            used.append(idx)
            parts.append((k, order, name, sha(raw[pos:rd.offset]), h["sha256"]))
        if k == 70:
            check(i == count-1 and not children and col in (0, 4), "callback slot")
            callback = ("@TA1", 0) if col == 0 else ("@MCB", frames-26)
            check(rd.fixed(124) == signal_block(*callback), "signal payload or time")
    check(rd.offset == len(raw) and total == 1+n+2*count+int(bool(callback)) and
          sorted(ids) == sorted(used) and {p[2] for p in parts} == set(hosts), "incomplete tree")
    if col == 7:
        check(not hosts and not callback and shape == [(5, 0), (47, 0)] and len(raw) == 344 and frames in (25, 100),
              "changed unpopulated selection")
    return parts, shape, callback


def audio_key(row, cut, hosts):
    start, length = int(row["start_sample"]), int(row["samples"])
    end = start + length
    tail = max(0, end-int(cut["cut_frames"])*1600)
    check(row["bus"] in ("SE", "VOICE") and row["render_allowed"] == "False" and
          row["cut_sha256"] == cut["sha256"] and row["address"] == cut["address"] and
          row["parent_frames"] == cut["cut_frames"] and start >= 0 and length > 0 and
          end == int(row["end_sample"]) and tail == int(row["past_primary"]) == int(row["past_own_cut"]) and
          row["timing"] == ("REVIEW_STOP_OR_CARRY" if tail else "INSIDE_BOUNDS_ONLY"), "sound boundaries")
    if row["origin"] == "primary":
        h = hosts[row["host"]]
        check(row["clock"] == "parent_frame" and row["key_offset"] == h["key_offset"] and
              row["host_sha256"] == h["sha256"] and start == 1600*int(h["start"]) == 1600*int(row["parent_frame"]),
              "unproven primary clock")
    else:
        check(row["origin"] == "event" and row["clock"] == "event_ms" and not row["host"] and
              row["parent_request"] == row["request"] and start == 0, "event-layer sound")
    return row["bus"], row["origin"], row["request"], row["sha256"], start, end


def layers_for_event(raw, context, parts, hosts, layers, sounds, db):
    pk, states, names, cache = context
    sites = list(base.sc.site_rows(raw, names, pk["z2d"], pk["z2d_add"], states, cache))
    check([x[0] for x in sites] == [x[2] for x in parts], "archive/tree order")
    per_host = grouped(layers, "host")
    calls = Counter(x["host"] for x in sounds if x["origin"] == "primary")
    check(set(per_host) <= set(hosts) and set(calls) <= set(hosts), "unbound site")
    out = []
    for part, site in zip(parts, sites, strict=True):
        slot, order, name, node_hash, zhash = part
        _, z2d, pics, head, actual, delta, motion, status, special = site
        host = hosts[name]
        start, length, loop = (int(host[k]) for k in ("start", "frames", "loop"))
        check(not special and status == host["status"] == "STRUCTURAL_KEY" and zhash == actual and
              len(pics) == len(per_host[name]) == int(host["layers"]) and not host["non_movie"] and
              z2d.count(b"reqSound") == int(host["calls"]) == calls[name] and
              delta == int(host["layout_delta"]) and (length, loop) == (head["scene_frame_count"], head["scene_loop_frame"])
              and motion["flags"] == json.loads(host["flags"]) and motion["offset"] == int(host["key_offset"]) and
              motion["fields"] == [start, start+length-1]*3+[-1] == json.loads(host["fields"]), "host clock")
        for p, z in zip(pics, per_host[name], strict=True):
            width, height = int(z["width"]), int(z["height"])
            first, end = int(z["first"]), int(z["end"])
            source = z["identity"]
            check((slot, width, height) in ((5, 416, 232), (31, 416, 232), (31, 144, 56), (47, 512, 288)) and
                  p["movie_media_reference"] == p["authored_layer_reference"] == z["source"]+".dgm" and
                  z["source"] == z["authored"] and p["movie_element_id"] == int(z["element"], 16) and
                  p["authored_blend_enum"] == int(z["blend"]) and p["effective_renderer_state"] ==
                  {0: 1, 13: 7}[int(z["blend"])] and
                  p["position"] == p["pivot"] == json.loads(z["xy"]) and p["scale"] == [1, 1] and
                  p["rotation"] == 0 and p["final_scale"] == p["opacity"] == float(z["opacity"]) == 1 and
                  start + p["start_frame"] == first and start + p["end_frame_inclusive"]+1 == end and
                  end-first == int(z["layout_frames"]) == int(z["source_frames"]), "layer or placement")
            if width == 416:
                check(db[source]["name"] == z["source"] and int(db[source]["frames"]) == end-first, "source")
            out.append(dict(event=z["event"], slot=slot, order=order, host=name, node_sha256=node_hash,
                            z2d_sha256=actual, parent_frames=host["cut_frames"], host_start=start,
                            host_frames=length, host_loop=loop, host_flags=host["flags"],
                            after_first_cycle=max(0, int(host["cut_frames"])-start-length),
                            source=source, name=z["source"], width=width, height=height,
                            visual_sha256=db[source]["visual_sha256"] if width == 416 else "",
                            first=first, end=end, blend=z["blend"], renderer_state=p["effective_renderer_state"]))
    return out


def parent(group, start, cut, scene, record):
    event = cut["event"]
    n = int(cut["cut_frames"])
    raw = group[record["offset"]:record["offset"]+record["total_size"]]
    check(sha(raw) == cut["sha256"] == record["sha256"] and
          int(cut["address"], 16) == start+record["offset"] and
          record["name"] == cut["cut"] == cut["scene"] == scene["name"] == event and
          n == record["frame_count"] == scene["presentation_frame_count"] and
          cut["cut_offset"] == "0" and cut["role"] == "primary" and
          scene["scene_references"] == [dict(type3_ordinal=record["type3_ordinal"], instance_offset_frames=0,
                                             target_name=event, target_frame_count=n)], "scene/primary disagreement")
    return raw


def signatures(frames, parts, signal, keys):
    # Ignore empty containers ONLY for the candidate comparison. Keep slot, sibling order,
    # exact node bytes (including parameters), host hash, signal, request identity and multiplicity.
    visual = [part for part in parts if part[0] == 5]
    check(visual, "no base picture")
    return digest((frames, visual)), digest((frames, parts, signal, sorted(keys)))


def evaluate(name, cut, col, raw, hosts, layers, sounds, assets):
    slots, table, db, context = assets
    n = int(cut["cut_frames"])
    parts, shape, signal = tree(raw, name, n, col, hosts, slots, table)
    images = layers_for_event(raw, context, parts, hosts, layers, sounds, db)
    keys = [audio_key(x, cut, hosts) for x in sounds]
    widths = Counter(x["width"] for x in images)
    check(bool(widths[416]) == (col != 7) and (col != 7 or not (images or sounds)) and
          (not widths[512] or (widths[512] == 2 and col == 4)), "wrong visual scope")
    visual, content = signatures(n, parts, signal, keys) if images else ("", "")
    tails = [x for x in sounds if int(x["past_primary"])]
    row = dict(event=name, column=col, frames=n, cut_sha256=cut["sha256"], address=cut["address"],
               slot_shape=json.dumps(shape), signal=signal[0] if signal else "", signal_at=signal[1] if signal else "",
               native=widths[416], buttons=widths[512], auxiliary=widths[144], requests=len(keys),
               voice_tails=sum(x["bus"] == "VOICE" for x in tails), tails=len(tails),
               base_signature=visual, comparison_signature=content,
               status="REVIEW_COMPOSITION" if images else "NO_LOCAL_LAYERS_KEEP_CONTEXT", render_allowed=False)
    return row, images


def candidates(cuts):
    groups = grouped([x for x in cuts if x["comparison_signature"]], "comparison_signature")
    out = []
    for key, rows in groups.items():
        if len(rows) < 2:
            continue
        out.append(dict(comparison_signature=key, members="|".join(x["event"] for x in rows),
                        frames=rows[0]["frames"], same_empty_slot_layout=len({x["slot_shape"] for x in rows}) == 1,
                        status="MATCHED_POPULATED_NODES_AND_AUDIO_ONLY_KEEP_ALL_CONTEXTS", remove_allowed=False))
    return out


def row_report(matrix, by_event):
    report = []
    for i, cells in sorted(matrix.items()):
        check(0 in cells and 4 in cells, "missing selector")
        risks = [k for k in cells.values() if by_event[k]["tails"]]
        report.append(dict(row=i, **{f"col_{c}": cells.get(c, "") for c in (0, 2, 4, 7)},
                           events_with_audio_tails="|".join(risks),
                           voice_tail_sites=sum(by_event[k]["voice_tails"] for k in cells.values()),
                           traversal_proven=False, render_allowed=False))
    return report


LEGACY = {
    "1363": ("v46", "9CA70C27309A6B0E23D039344596586444D2FF33B8C04159A95B8A714D53F572"),
    "1545": ("v57", "43FF9B102CD01F57869EF7706D3548D72D43F08800879E057EEC0910935AE6CB"),
}


def compare_legacy(root, pins, db, placements, native):
    past, = geo.readback(root, pins, "final_media_history_audit_v309_20261212", base.backlog.V309, ["MEDIA.csv"])
    by_name = geo.keyed(list(db.values()), "name")
    catalog, members = [], {}
    for item in past:
        if (item["family"], item["width"], item["height"]) != (F, "416", "232"):
            continue
        version, expected = LEGACY[item["frames"]]
        path = Path(item["canonical_for_audit"])
        binding.history.link(pins, path, item["sha256"])
        manifest = geo.pinned(pins, path.parent/"material_collection_manifest.json", expected)
        check(item["screen"] == "no_audio" and manifest["output_sha256"] == item["sha256"] and
              manifest["direct_stream_copy"] and manifest["visual_only_output"], "unexpected legacy scope")
        keys = []
        for x in manifest["sources"]:
            z = by_name[x["official_name"]]
            key = z["identity"]
            check(x["source_sha256"] == z["mp4_sha256"] and key not in members, "legacy membership")
            members[key] = version
            keys.append(key)
        check(sum(int(db[k]["frames"]) for k in keys) == int(item["frames"]), "legacy duration")
        aux = 512 if version == "v46" else 144
        events = {x["event"] for x in placements if x["width"] == aux}
        scope = {x["source"] for x in native if x["event"] in events}
        prior = set(manifest["component_events"])
        missing = sorted(events-prior)
        check(set(keys) <= scope and prior <= events and
              (missing, scope-set(keys)) == (([F+"_"+i for i in ("246", "248", "250", "252")], {"patch:239"})
                                            if version == "v46" else ([], set())), "historical delta")
        catalog.append(dict(version=version, path=str(path), sha256=item["sha256"], frames=item["frames"],
                            old_events=len(prior), now_with_416=len(events), added_events="|".join(missing),
                            old_clips=len(keys), current_clips=len(scope), added_clips="|".join(sorted(scope-set(keys))),
                            status="SILENT_MATERIAL_NOT_A_SCENE"))
    check(Counter(members.values()) == {"v46": 49, "v57": 24}, "old catalog census")
    return members, catalog


def compare_frames(db, pins, sources):
    # Direct packet slices: do not reuse the old MP4 or infer a placement from its name.
    packs = geo.duo.overlay.containers(pins)
    seen = defaultdict(set)
    sequences = {}
    for item in sources:
        key = item["identity"]
        _, alpha, ids, stats = base.decode_one(packs, db[key])
        check(len(ids) == int(item["frames"]) and not stats["ignored_sfa_packets"], "unexpected media")
        item.update(dgm_sha256=stats["sha256"], decoded_yuv_alpha_sequence_sha256=stats["sha_pairs"],
                    nonzero_alpha_frames=int((alpha.max(axis=1) > 0).sum()), distinct_frames=len(set(ids)))
        sequences[key] = ids
        for frame in ids:
            seen[frame].add(key)
    for item in sources:
        key = item["identity"]
        ids = sequences[key]
        item.update(shared_frames=sum(len(seen[i]) > 1 for i in ids),
                    same_frame_sources="|".join(sorted(set().union(*(seen[i] for i in ids))-{key})))
    return dict(decoded_frames=sum(map(len, sequences.values())), unique_yuv_alpha=len(seen),
                exact_shared_keys=sum(len(ids) > 1 for ids in seen.values()))


def build(root):
    pins = {}
    coverage = binding.prior
    audio, = geo.readback(root, pins, coverage.OUT, binding.V445, ["AUDIO_SITES.csv"])
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", base.sc.DIRECT)
    ref = direct["inputs"]["routes"]
    routes = [z for z in geo.pinned(pins, Path(ref["path"]), ref["sha256"]) if z["kind"] == "142" or z["base_name"] == F]
    events, cuts, hosts, layers = geo.readback(root, pins, base.sc.OUT, base.action.cz.V320,
                                               ["EVENTS.csv", "CUTS.csv", "HOSTS.csv", "LAYERS.csv"])

    def local(data):
        return [x for x in data if x["family"] == F]

    events, cuts = (geo.keyed(local(data), "event") for data in (events, cuts))
    hosts, layers, audio = (grouped(local(data)) for data in (hosts, layers, audio))
    matrix, columns = selectors(routes, events)
    check(set(cuts) == set(events) and len(cuts) == 260 and
          set(hosts) | set(layers) | set(audio) <= set(events), "different population")
    binary, _ = geo.native(root, pins)
    pk, states, names = geo.archives(root, pins, binary)
    viewport = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                          "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    slots = {tuple(x["hash_words"]): x for x in viewport["project"]["layers"]}
    db = geo.keyed([z for z in geo.pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv",
                                          base.sc.BINDINGS) if z["owner"] == F], "identity")
    check(set(db) == {f"patch:{i}" for i in range(144, 270)} and
          len({x["visual_sha256"] for x in db.values()}) == 126, "native source population")
    groups, = geo.readback(root, pins, "native416_archive_index_v345_20261213", coverage.V345, ["GROUPS.csv"])
    group, = local(groups)
    first = int(group["first"])
    data = pk["gdb"][first:int(group["end"])]
    check(sha(data) == group["sha256"] and group["dir_kind"] == "142", "group binding")
    records = binding.index.gd.parse_group_chunk(data)["records"]
    check(Counter(x["record_type"] for x in records) == {0: 1, 1: 1, 2: 260, 3: 260, 4: 1}, "record counts")
    entry, = [x for x in records if x["record_type"] == 1]
    table, extra = binding.declared(data, entry)
    check(len(table) == 154 and not extra and set(table) == {z["host"] for hs in hosts.values() for z in hs},
          "incomplete resource table")
    scenes, types = (geo.keyed([x for x in records if x["record_type"] == k], "name") for k in (2, 3))
    cache = {}
    assets = slots, table, db, (pk, states, names, cache)
    summary, placements, sounds = [], [], []
    for name, cut in sorted(cuts.items()):
        raw = parent(data, first, cut, scenes[name], types[name])
        row, images = evaluate(name, cut, columns[name], raw, geo.keyed(hosts[name], "host"),
                               layers[name], audio[name], assets)
        summary.append(dict(**row, scene_sha256=scenes[name]["sha256"], positions=events[name]["routes"]))
        placements.extend(images)
        sounds.extend(audio[name])
    check(set(cache) == set(table), "unseen child")
    by_event = geo.keyed(summary, "event")
    selection = row_report(matrix, by_event)
    pairs = candidates(summary)
    native = [z for z in placements if z["width"] == 416]
    uses = grouped(native, "source")
    orphan = sorted(set(db)-set(uses))
    check(orphan == ["patch:187", "patch:245"] and not any(json.loads(db[k]["type3"]) for k in orphan),
          "different unplaced assets")
    members, catalog = compare_legacy(root, pins, db, placements, native)
    sources = [dict(identity=x, source=db[x]["name"], visual_sha256=db[x]["visual_sha256"], legacy=members.get(x, ""),
                    frames=db[x]["frames"], references=len(uses[x]), events="|".join(z["event"] for z in uses[x]),
                    status="BOUND_NOT_SCHEDULED" if uses[x] else "NO_TYPE3_EDGE_KEEP_UNRESOLVED") for x in db]
    tails = [z for z in sounds if int(z["past_primary"])]
    unmarked = [z for z in routes if z["resolved_source_count"] == "0" and by_event[z["scene_name"]]["native"]]
    over = {z["event"] for z in placements if z["width"] == 512 and z["after_first_cycle"]}

    def unique(key):
        return len({z[key] for z in summary if z[key]})

    info = dict(family=F, rows=len(selection), positions=len(routes), events=len(summary),
                columns=dict(Counter(columns.values())), host_sites=sum(map(len, hosts.values())),
                resource_slots=len(table), native_events=sum(bool(x["native"]) for x in summary),
                native_references=len(native), native_unique=len(db)-len(orphan), unresolved=orphan,
                with_buttons=sum(bool(x["buttons"]) for x in summary), past_first_button_cycle=len(over),
                historical_silent_clips=len(members), frame_comparison=compare_frames(db, pins, sources),
                no_local_layer=sum(not x["native"] for x in summary),
                zero_legacy_lookup_with_native=dict(positions=len(unmarked), events=len({z["scene_name"] for z in unmarked})),
                signals=dict(Counter(x["signal"] for x in summary if x["signal"])),
                slot5_clock_classes=unique("base_signature"), comparison_classes=unique("comparison_signature"),
                candidate_clusters=len(pairs), sound_sites=len(sounds), sound_requests=len({x["request"] for x in sounds}),
                voice_tails=sum(x["bus"] == "VOICE" for x in tails), tails=len(tails),
                events_with_tails=len({x["event"] for x in tails}),
                rows_with_tails=sum(bool(x["events_with_audio_tails"]) for x in selection),
                scope="Base signatures retain the parent span. Populated-node matches ignore empty slots, not evidence for deletion.",
                unresolved_actions=["Prove selector transitions and signal targets; do not render empty columns as black.",
                                    "Resolve the two orphan sources, parent loops, renderer state 7 and button layer lifetime.",
                                    "Prove event bus start/stop/carry and the one caption with no local request."],
                render_allowed=False, upload=False, human_approved=False)
    return base.policy.outputs(info, pins, ROWS=selection, EVENTS=summary, FIRST_CYCLE_LAYERS=placements,
                               NATIVE_SOURCES=sources, SOUNDS=sounds, TAILS=tails, MATCH_CANDIDATES=pairs,
                               LEGACY_COVERAGE=catalog)


def run(root, mode):
    docs = build(root)
    binding.prior.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
