"""Audit counter scenes and their companion roots, including explicit empty layers.

Only visit nodes in declared order. Presence in a table is not evidence that
SetScene succeeded, that playback advanced, or that a scene was displayed.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import struct
from zipfile import ZipFile

from . import audit_ac0912_counter_delivery as delivery
from . import audit_ac1103_secondary_boundaries as boundary
from . import audit_native416_layer_handoffs as transfer
from .audit_final_media_history import check, sha

geo, fam, stages, link, scope = delivery.geo, delivery.fam, delivery.stages, delivery.link, delivery.scope
nodes = link.nodes
OUT = "ac0912_counter_roots_v535_20261216"
V416 = "6B0054E32828FFEF0E9AA5A3115929B0B9A03D782271A6BDBF923CE66B567C1B"
V380 = "048E540BF75DB8347F5CB54EAD655C1FA4E3D34A871F2F469555527175F34D37"
NO_KEY = {("ac5405_009", "ac5405_felicia_05_10to100.z2d"), ("ac8050_006", "ac8002_chance_btn_CC")}


def anchors(root, pins, binary):
    sets, = geo.readback(root, pins, boundary.OUT, V416, ["NATIVE.csv"])
    advances, = geo.readback(root, pins, transfer.OUT, V380, ["NATIVE.csv"])
    live = boundary.native(root, pins, binary)
    step = geo.parent.native(binary.read_bytes(), geo.duo.abi.GAME, "libGameProc", transfer.WORDS,
                             transfer.CALLS, {0x44B81F0: (0x42B0060, "CGFDirectionNodeLayer11AdvanceTime")})
    check(sets == live and advances == step, "scene loop, layer selection or clock changed")
    return [dict(origin=k, **z) for k, rows in (("v416", sets), ("v380", advances)) for z in rows]


def vector(rd):
    n = rd.i32()
    check(0 <= n <= 32, "resource vector bound")
    ids = [rd.i32() for _ in range(n)]
    check(len(set(ids)) == n and all(i >= 0 for i in ids), "ambiguous resource vector")
    return set(ids)


def read_callback(rd, frames, *, extra_tags=()):
    start = rd.offset
    check(rd.i32() == 40 and rd.string255() == "Callback" and rd.fixed(8) == bytes.fromhex("3b083a39855a27a8")
          and struct.unpack("<9i", rd.fixed(36)) == (-1, -1, 0, 0, 0, 256, 0, 1, 0) and
          struct.unpack("<5I", rd.fixed(20)) == (5, 0x90052, 0, 0, 1), "different callback")
    frame = rd.f32()
    check(0 <= frame < frames and frame.is_integer() and rd.i32() == 0 and rd.string255() == "callSign" and
          rd.fixed(8) == bytes.fromhex("253af8c01d7ca478") and (rd.i32(), rd.i32()) == (1, 2), "callback key")
    name = rd.string255()
    check(name in ("@CCE", "@IRC", "@RNT", "@IBT", *extra_tags) and rd.offset == start+124,
          "unexpected call sign")
    return name, int(frame)


def read_leaf(rd, cut, order, *, unkeyed=()):
    start = rd.offset
    check(rd.i32() == 20, "expected resource leaf")
    name = rd.string255()
    node = nodes.parse_node(rd.data, name, allow_keyed_float=True)
    check(int(node["offset_hex"], 16) == start and node["node_type"] == 20 and node["motion_count"] == 1
          and node["top_level_parameter_ids"] == [9, 11, 14, 16, 19, 21], "resource layout")
    rd.offset = int(node["parameter_payload_end_offset_hex"], 16)
    header = struct.unpack("<4i", rd.fixed(16))
    check(header[:3] == (6, 721154, 0) and header[3] in (0, 1), "motion type or count")
    row = dict(order=order, leaf=hex(start), name=name, dynamic=name in scope.TARGETS, keys=header[3])
    if not header[3]:
        check((cut, name) in NO_KEY or (cut, name) in unkeyed, "different unkeyed leaf")
        return dict(row, slot="", first="", last="", mode="", continue_flag="")
    words = struct.unpack("<7f4Bi", rd.fixed(36))
    check(words[0].is_integer() and words[1].is_integer() and words[-1] >= 0 and
          words[7] == words[10] == 0 and words[8] in (1, 2, 3) and words[9] in (0, 1), "motion key")
    return dict(row, slot=words[-1], first=int(words[0]), last=int(words[1]), mode=words[8], continue_flag=words[9])


def scene(raw, cut, frames, mapping, *, additional=None):
    rd = nodes.Reader(raw, 0)
    check(rd.fixed(4) == b"GDB\x03" and rd.u32()+8 == len(raw), "cut size")
    rd.fixed(8)
    check((rd.i32(), rd.i32(), rd.i32(), rd.string255()) == (frames, 0, frames-1, cut), "cut header")
    all_ids, fixed = vector(rd), vector(rd)
    total = rd.i32()
    base = struct.unpack("<12i", rd.fixed(48))
    count = base[9]
    check(0 <= count <= 12 and (count or additional is not None) and
          base == (0, 2, 0, -1, -1, 0, 0, 0, 256, count, 0, 0), "tree extent")
    options = {} if additional is None else additional
    layers, used = {}, []
    for _ in range(count):
        pos = rd.offset
        name, pair, children = link.guide.proj.container(rd, 38)
        slot = mapping.get(pair)
        check(slot is not None and name == slot["name"] and slot["index"] not in layers and
              children in (1, 2), "wrong or repeated project layer")
        check(rd.i32() == 8 and rd.string255() == "2DLayer" and
              (rd.u32(), rd.u32()) == (3730981313, 4199595419), "different container")
        parent = struct.unpack("<9i", rd.fixed(36))
        n = parent[6]
        check(0 <= n <= 8 and parent == (-1, -1, 0, 0, 0, 256, n, 0, 0), "container extent")
        leaves = [read_leaf(rd, cut, order, unkeyed=options.get("unkeyed", ())) for order in range(n)]
        used.extend(leaves)
        tag, frame = read_callback(rd, frames, extra_tags=options.get("tags", ())) if children == 2 else ("", "")
        viewport = slot["effective_viewport"]
        layers[slot["index"]] = dict(layer=slot["index"], layer_name=name, root=hex(pos),
                                     hash_low=pair[0], hash_high=pair[1], buffer=slot["render_buffer_target"],
                                     viewport=f'{viewport["width"]}x{viewport["height"]}',
                                     callback=tag, callback_frame=frame, leaves=leaves)
    keyed = [q for q in used if q["keys"]]
    extras = options.get("selectors", {})
    check({q["name"]: q["slot"] for q in keyed if q["name"] in extras} == extras,
          "unexpected extra selector binding")
    check(rd.offset == len(raw) and total == 1+2*count+len(used)+sum(bool(q["callback"]) for q in layers.values())
          and len(keyed) == len(all_ids)+options.get("duplicate_count", 0) and
          {q["slot"] for q in keyed} == all_ids and
          {q["slot"] for q in keyed if not q["dynamic"] and q["name"] not in extras} == fixed,
          "unconsumed tree or changed slot identity")
    return layers


def classify(entry):
    if entry is None:
        return "UNLISTED"
    if not entry["leaves"] and not entry["callback"]:
        return "EMPTY_ROOT"
    if any(v["dynamic"] for v in entry["leaves"]):
        return "COUNTER"
    return "OTHER_ROOT"


def parent_changes(per_event):
    result = []
    for event, trees in sorted(per_event.items()):
        check(sorted(trees) == list(range(len(trees))), "missing scene index")
        sites = [(i, k) for i, t in trees.items() for k, z in t.items() if classify(z) == "COUNTER"]
        if not sites:
            continue
        (i, k), = sites
        for j, t in sorted(trees.items()):
            if i != j:
                result.append(dict(event=event, counter_layer=k, counter_index=i, companion_index=j,
                                   order="BEFORE" if j < i else "AFTER", same_layer=classify(t.get(k)),
                                   visible_proven=False))
    return result

def build(root):
    pins = {}
    binary = link.resources(root, pins)
    proof = anchors(root, pins, binary)
    cases, expected = geo.readback(root, pins, scope.OUT, delivery.reg.V532, ["SCENES.csv", "SLOTS.csv"])
    cuts, ev = geo.readback(root, pins, scope.sc.OUT, link.V320, ["CUTS.csv", "EVENTS.csv"])
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", scope.sc.DIRECT)
    with ZipFile(direct["apk"]) as apk:
        gb = apk.read("assets/gdb.bin")
    check(sha(gb) == direct["members"]["gdb"], "GDB drift")
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    check(len(slots) == 105 and {x["index"] for x in slots.values()} == set(range(105)), "GDP scope")
    existing = {s["event"] for s in cases}
    more = {s["event"] for s in ev if s["family"] in ("ac0912", "ac7206") and s["event"] not in existing}
    check(len(more) == 204 and all(z["primary_index"] == "0" for z in ev if z["event"] in more), "companion set")
    work = cases + [dict(z, scene_index=int(z["role"] != "primary"), frames=z["cut_frames"],
                         instance=z["cut_offset"], cut_sha256=z["sha256"], counter="False")
                    for z in cuts if z["event"] in more]
    dynamic = {(z["event"], z["target"]): z for z in expected}
    seen, roots, leaves, callbacks = set(), [], [], []
    trees = defaultdict(dict)
    for z in work:
        event, i, cut = z["event"], int(z["scene_index"]), z["cut"]
        pos = int(z["address"], 16)
        raw = gb[pos:pos+8+struct.unpack_from("<I", gb, pos+4)[0]]
        check(sha(raw) == z["cut_sha256"] and i not in trees[event], "scene source or index drift")
        tree = scene(raw, cut, int(z["frames"]), slots)
        trees[event][i] = tree
        check(any(classify(s) == "COUNTER" for s in tree.values()) == (z["counter"] == "True"), "counter scope")
        for k, item in tree.items():
            label = dict(family=z["family"], event=event, scene_index=i, scene=z["scene"], cut=cut, layer=k)
            root_info = {key: value for key, value in item.items() if key not in ("layer", "leaves")}
            roots.append(dict(**label, **root_info, cut_sha256=z["cut_sha256"], instance=z["instance"],
                              frames=z["frames"], children=len(item["leaves"]), state=classify(item)))
            if item["callback"]:
                callbacks.append(dict(**label, tag=item["callback"], local_frame=item["callback_frame"],
                                      scene_frame=int(z["instance"])+item["callback_frame"], observed=False))
            for node in item["leaves"]:
                if node["dynamic"]:
                    key = event, node["name"]
                    ref = dynamic[key]
                    check(key not in seen and ref["scene"] == z["scene"] and ref["node"] == node["leaf"] and
                          int(ref["slot"]) == node["slot"] and int(ref["local_first"]) == node["first"],
                          "selector node mismatch")
                    seen.add(key)
                leaves.append(dict(**label, **node))
    changes = parent_changes(trees)
    layer_counts = Counter(z["layer"] for z in roots if z["state"] == "COUNTER")
    check(seen == set(dynamic) and len(seen) == len(expected) == 620 and len(trees) == 328 and len(work) == 429
          and len(roots) == 1545 and len(leaves) == 1639 and sum(z["keys"] for z in leaves) == 1637
          and layer_counts == {5: 57, 6: 2, 16: 22, 27: 14, 84: 29}, "incomplete scene coverage")
    check(Counter((z["order"], z["same_layer"]) for z in changes) ==
          {("BEFORE", "EMPTY_ROOT"): 31, ("BEFORE", "OTHER_ROOT"): 1, ("BEFORE", "UNLISTED"): 63,
           ("AFTER", "UNLISTED"): 2} and
          Counter(z["tag"] for z in callbacks) == {"@CCE": 16, "@IRC": 1, "@RNT": 10, "@IBT": 4},
          "unexpected companion or callback")
    summary = dict(events=len(trees), scenes=len(work), definitions=len(roots), leaves=len(leaves),
                   empty=sum(z["state"] == "EMPTY_ROOT" for z in roots), layer_counts=dict(layer_counts),
                   no_motion_key=2, callbacks=len(callbacks), companion_scenes=len(changes), native_sites=len(proof),
                   scope="Declared roots in 124 counter events plus remaining 07/41 wheel and paint events. "
                         "Selection markers, empty definitions and actual player termination are different. "
                         "No cut order is evidence of a real request or successful draw.",
                   render_allowed=False, human_approved=False, upload=False)
    return stages.policy.outputs(summary, pins, ROOTS=roots, LEAVES=leaves, COMPANIONS=changes,
                                 CALLBACKS=callbacks, SITES=proof)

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
