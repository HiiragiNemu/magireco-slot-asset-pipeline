"""ac5001: bind the 36 selector combinations to the actual foreground masks, not 36 long plays."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import struct

import numpy as np

from . import audit_native416_instance_bindings as binding
from .audit_final_media_history import check, sha

geo, base, history = binding.geo, binding.base, binding.history
edit = binding.prior.delivery.guide.edit
proj = base.proj
F = "ac5001"
V446 = "986A6D35606D13D94EC5DC784AC0B4DC2B3ADDD9ED891089E4349C3AAA08F87C"
OUT = "ac5001_flying_coverage_v447_20261215"
LP = "ac5101_1G_lev_lp"
TREE = ((5, 5), (22, 1), (41, 1))


def hierarchy(raw, event, hosts, slots, table):
    # This family has five siblings in slot 5. Keep the generic reader's smaller limit elsewhere.
    rd = proj.nodes.Reader(raw, 16)
    check((rd.i32(), rd.i32(), rd.i32(), rd.string255()) == (430, 0, 429, event), "different event")
    ids = [rd.i32() for _ in range(8)]
    check(ids[0] == 7 and ids == [rd.i32() for _ in range(8)] and len(set(ids[1:])) == 7 and
          struct.unpack("<13i", rd.fixed(52)) == (14, 0, 2, 0, -1, -1, 0, 0, 0, 256, 3, 0, 0), "root shape")
    used = []
    for layer, size in TREE:
        text, pair, count = proj.container(rd, 38)
        slot = slots[pair]
        check(count == 1 and slot["name"] == text and slot["index"] == layer and
              proj.container(rd, 8, story_captions=size) == ("2DLayer", (3730981313, 4199595419), size),
              "different slot or child count")
        for _ in range(size):
            pos = rd.offset
            rd.i32()
            label = rd.string255()
            node = proj.nodes.parse_node(raw, label, allow_keyed_float=True)
            k = int(node["parameter_payload_end_offset_hex"], 16)+16
            rd.offset = k+32
            resource = rd.i32()
            check(resource in ids[1:] and 0 <= resource < len(table), "resource slot")
            name = table[resource]
            expected = name+".z2d"+("_copy" if event == "ac5001_007" and name == LP else "")
            h = hosts[name]
            check(label == expected and int(node["offset_hex"], 16) == pos and node["secondary_index"] == -1
                  and node["node_hash"] == [0, 0] and node["secondary_name"] == "" and
                  node["node_flags"] == [0, 1, int(name == LP)], "instance or transform changed")
            proj.dispatch.validate_node(node, raw, h)
            used.append(resource)
    check(rd.offset == len(raw) and set(used) == set(ids[1:]) and {table[k] for k in used} == set(hosts)
          and used[0] == 36 and used[1] < 36 and used[2] == 38 and set(used[3:5]) == {40, 41}
          and used[5:] == [37, 39], "unexplained parent bytes")
    return used


def local(rows):
    return [x for x in rows if x["family"] == F]


def verify_audio(rows, events):
    check(len(rows) == 72 and {x["event"] for x in rows} == set(events), "sound population")
    for key, bus, origin, start, samples in (("2833", "VOICE", "primary", 52800, 223513),
                                             ("1512", "SE", "event", 0, 390001)):
        hits = [x for x in rows if x["request"] == key]
        check(len(hits) == len(events) and {x["event"] for x in hits} == set(events) and
              len({x["sha256"] for x in hits}) == 1 and all((x["origin"], x["bus"], int(x["start_sample"]),
                int(x["samples"]), x["timing"]) == (origin, bus, start, samples, "INSIDE_BOUNDS_ONLY")
                for x in hits), "different sound source or onset")


def layer_ids(host, site, previous, db):
    name, raw, pics, header, digest, delta, motion, status, special = site
    check(name == host["host"] and digest == host["sha256"] and not special and not delta and
          status == "STRUCTURAL_KEY" and motion["fields"] == [0, 199, 0, 199, 0, 199, -1] and
          motion["flags"] == [0, 2, 0] and (header["scene_frame_count"], header["scene_loop_frame"],
          header["canvas_width"], header["canvas_height"]) == (200, 0, 1024, 576) and
          len(pics) == len(previous) == 4 and b"reqSound" not in raw, "different flying host")
    proj.dispatch.resources(raw, header, pics)
    ids = []
    for i, (p, row) in enumerate(zip(pics, previous, strict=True)):
        tag = row["identity"]
        end = 183 if i == 3 else 163
        check(tag in db and row["host"] == name and row["source"] == db[tag]["name"] and
              p["movie_media_reference"] == p["authored_layer_reference"] == row["source"]+".dgm" and
              p["position"] == p["pivot"] == [512, 288] and p["position_z"] == p["rotation"] == 0 and
              p["scale"] == [1, 1] and p["final_scale"] == p["opacity"] == p["effective_renderer_state"] == 1 and
              p["movie_element_id"] == 0x70000000+i and p["start_frame"] == int(row["first"]) == 63 and
              p["end_frame_inclusive"]+1 == int(row["end"]) == end and int(db[tag]["frames"]) == end-63,
              "nontrivial flying layer")
        ids.append(tag)
    return ids


def windows(mask):
    live = np.flatnonzero(mask.reshape(len(mask), -1).max(axis=1))
    check(len(live) > 0 and len(live) == live[-1]-live[0]+1, "empty or disjoint matte")
    return int(live[0]), int(live[-1])+1


def decode(db, packs):
    sources, masks, variants = [], {}, {}
    for i in range(12):
        tag = f"patch:{i}"
        yuv, a, _, stats = base.decode_one(packs, db[tag])
        check(not stats["ignored_sfa_packets"], "unexpected embedded stream")
        rgb, mask = edit.rgb(yuv), a.reshape(len(a), 232, 416)
        first, end = windows(mask)
        row = dict(**stats, name=db[tag]["name"], start_visible=first, end_visible_exclusive=end,
                   merged_on_common_sha256="", changed_channels="")
        if i == 0:
            bg, bg_mask = rgb, mask
            check(len(bg) == 120 and (first, end) == (0, 102), "common tail changed")
        else:
            check(len(rgb) == 100 and np.all(bg_mask[first:end] == 255), "unexpected common transparency")
            masks[tag] = mask
            merged = geo.duo.source_over(bg[:100], rgb, mask)
            row.update(merged_on_common_sha256=sha(merged), changed_channels=int(np.count_nonzero(merged != bg[:100])))
            check(row["changed_channels"] > 0, "invisible variant")
            variants[tag] = merged
        sources.append(row)
    check(len({x["merged_on_common_sha256"] for x in sources[1:]}) == 11, "equivalent variants")
    return sources, masks, variants, bg, bg_mask


def factor(maps, masks, variants, bg, bg_mask):
    sets = [sorted({row[k] for row in maps}) for k in ("flower", "person", "attribute")]
    check([len(z) for z in sets] == [2, 3, 6] and len(maps) == 36 and
          {(x["flower"], x["person"], x["attribute"]) for x in maps} == set(product(*sets)),
          "incomplete variant grid")
    # Foregrounds can share a frame without sharing pixels. A frame-range test is not sufficient.
    alpha_hash = sha(np.ascontiguousarray(bg_mask[:102]))
    for x in maps:
        tags = x["flower"], x["person"], x["attribute"]
        used = np.zeros_like(bg_mask[:100], dtype=bool)
        merged = bg.copy()
        for tag in tags:
            fresh = masks[tag] > 0
            check(not np.any(used & fresh), "occlusion requires order")
            np.copyto(merged[:100], variants[tag], where=fresh[..., None])
            used |= fresh
        # Null background tail is not evidence of a black frame.
        x.update(foreground_signature=sha((sha(merged[:102])+alpha_hash).encode()),
                 visible_end_exclusive=165, full_presentation=False)
    check(len({x["foreground_signature"] for x in maps}) == 36, "collapsed compositions")


def build(root):
    pins = {}
    coverage = binding.prior
    instances, = geo.readback(root, pins, binding.OUT, V446, ["INSTANCES.csv"])
    alias, = local(instances)
    check(alias["host"] == LP and alias["event"] == "ac5001_007" and alias["binding"] == "RESOURCE_SLOT",
          "unbound LP")
    audio, = geo.readback(root, pins, coverage.OUT, binding.V445, ["AUDIO_SITES.csv"])
    cuts, hosts, events = geo.readback(root, pins, base.sc.OUT, base.action.cz.V320,
                                       ["CUTS.csv", "HOSTS.csv", "EVENTS.csv"])
    events, cuts = geo.keyed(local(events), "event"), geo.keyed(local(cuts), "event")
    verify_audio(local(audio), events)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", base.sc.DIRECT)
    ref = direct["inputs"]["routes"]
    routes = [z for z in geo.pinned(pins, Path(ref["path"]), ref["sha256"]) if z["kind"] == "136" or z["base_name"] == F]
    check(len(events) == len(routes) == 36 and set(events) == set(cuts) == {z["scene_name"] for z in routes} and
          [int(x["row_index"]) for x in routes] == list(range(36)), "selector order drift")
    binary, _ = geo.native(root, pins)
    packed, states, names = geo.archives(root, pins, binary)
    layers, db, packs = base.render_inputs(root, pins)
    db = {k: v for k, v in db.items() if v["owner"] == F}
    check(set(db) == {f"patch:{k}" for k in range(12)}, "family resources changed")
    viewport = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                          "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    slots = {tuple(x["hash_words"]): x for x in viewport["project"]["layers"]}
    group_rows, = geo.readback(root, pins, "native416_archive_index_v345_20261213", coverage.V345, ["GROUPS.csv"])
    group, = local(group_rows)
    g = packed["gdb"][int(group["first"]):int(group["end"])]
    check(sha(g) == group["sha256"] and group["dir_kind"] == "136", "group binding")
    entry, = [x for x in binding.index.gd.parse_group_chunk(g)["records"] if x["record_type"] == 1]
    table, extra = binding.declared(g, entry)
    check(len(table) == 42 and not extra, "resource table not exhausted")
    maps, cache = [], {}
    for z in routes:
        name = z["scene_name"]
        event, cut = events[name], cuts[name]
        check(z["base_name"] == F and z["kind"] == "136" and z["selector_raw"] == "0" and
              z["event_info_index"] == event["info"] and z["code_ascii_le"] == event["key"] and
              event["routes"] == z["row_index"]+":0" and not event["overlays"] and not event["secondary"],
              "selector key mismatch")
        p = int(cut["address"], 16)
        raw = packed["gdb"][p:p+8+struct.unpack_from("<I", packed["gdb"], p+4)[0]]
        check(sha(raw) == cut["sha256"] and int(cut["cut_frames"]) == 430, "parent hash")
        h = geo.keyed([x for x in hosts if x["event"] == name], "host")
        if name == alias["event"]:
            check(LP not in h and alias["cut_sha256"] == cut["sha256"], "alias drift")
            h[LP] = alias
        used = hierarchy(raw, name, h, slots, table)
        key = table[used[1]]
        sites = {x[0]: x for x in base.sc.site_rows(raw, names, packed["z2d"], packed["z2d_add"], states, cache)}
        signal = sites[table[38]][1]
        check(signal.count(b"callSign") == 1 and b"@CT1" in signal, "missing receiver boundary")
        rows = [q for q in layers if q["event"] == name and q["host"] == key]
        flower, person, attr, bg = layer_ids(h[key], sites[key], rows, db)
        check(bg == "patch:0", "different background")
        maps.append(dict(row=z["row_index"], event=name, event_key=event["key"], address=cut["address"],
                         cut_sha256=cut["sha256"], resource_order=json.dumps(used), flying=key,
                         z2d_sha256=h[key]["sha256"], flower=flower, person=person, attribute=attr, background=bg))
    proofs, masks, variants, bg, alpha = decode(db, packs)
    factor(maps, masks, variants, bg, alpha)
    summary = dict(family=F, selector_count=len(maps), primitive_count=len(db), unique_flying_overlays=36,
                   layer_references=288, primary_native416_references=252, shared_signal="@CT1",
                   dedup="2 flowers x 3 people x 6 attributes over one background. No pixel overlap among variants.",
                   scope="Default isolated flying host only, not 36 distinct entire films or proof of runtime visibility.",
                   unresolved=["signal receiver and actual reordering", "slot 22 title scheduled concurrently at 63-74",
                               "LP starts at 130 and second background at 181", "caption and audio presentation"],
                   upload=False, human_approved=False, render_allowed=False)
    return base.policy.outputs(summary, pins, SELECTORS=maps, SOURCES=proofs)


def run(root, mode):
    docs = build(root)
    binding.prior.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), "ac5001 36 unique foregrounds / 12 sources")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
