"""Audit only: bind the five Uwanose selectors to the exact scene's choice lists."""
import argparse
from pathlib import Path
import struct
from zipfile import ZipFile

from . import audit_ac0912_guide_coverage as guide
from . import audit_native416_instance_bindings as inst
from . import audit_native416_prompt_devices as devices
from .audit_final_media_history import check, sha

geo, fam, stages, counter = devices.geo, devices.fam, devices.stages, devices.counter
nodes, sc = guide.proj.nodes, guide.sc
gd = sc.cb.gd
OUT = "ac0912_counter_choices_v527_20261216"
V320 = "98471737118648D1548099B7599E5C4BCD93FDD22DA79BD40E497B705D8CC436"
TYPE1 = "C5F754512DF5DC83742040695BF3F7A758451EBE7FB01592BC3205E010981A1C"
SCENE = "D79A04EDA958D08B982E2A73948222FD5A580C02011DF71EE326CEE5BCF8BBB4"
CUT = "97CB5B5BF757C32AF2C7FB885C1F52F6C67C7B75C43FF1C92540CB3BB735E4DD"
ORDER = (233, 229, 230, 231, 232)
PLACES = ("0001", "0010", "0100", "1000")


def resources(root, pins):
    ref = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]["binary"]
    binary = Path(ref["path"])
    check(ref["sha256"] == geo.duo.abi.GAME, "wrong host name index")
    geo.history.link(pins, binary, ref["sha256"])
    return binary


def source(root, pins):
    binary = resources(root, pins)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    with ZipFile(direct["apk"]) as apk:
        gb, gi = (apk.read("assets/"+k+".bin") for k in ("gdb", "gdb_add"))
    check(sha(gb) == direct["members"]["gdb"] and sha(gi) == direct["members"]["gdb_add"], "archive drift")
    starts = struct.unpack("<292I", gi)
    idx = gd.archive_indices(gd.read_scene_group_names(binary), gd.read_gdb_archive_names(binary), starts, gb)
    lo, hi = starts[idx["ac0912"]:idx["ac0912"]+2]
    chunk = gb[lo:hi]
    records = gd.parse_group_chunk(chunk)["records"]
    check(lo == 0x4D6E84 and struct.unpack_from("<3I", chunk, 160) == (225, 10, 197) and
          sum(z["record_type"] == 2 for z in records) == 197, "group bounds")
    entry, = [z for z in records if z["record_type"] == 1]
    check(entry["sha256"] == TYPE1 and entry["offset"] == 200 and entry["total_size"] == 15348, "type1")
    names, tail = inst.declared(chunk, entry)
    check(len(names) == len(set(names)) == 225 and len(tail) == 1052, "table split")
    scene, = [z for z in records if z["record_type"] == 2 and z.get("name") == "Uwanose"]
    check(scene["sha256"] == SCENE and scene["presentation_frame_count"] == 240 and
          scene["scene_references"] == [dict(type3_ordinal=212, instance_offset_frames=0,
                                             target_name="ac8050_001", target_frame_count=240)], "scene")
    cut, = [z for z in records if z["record_type"] == 3 and z["type3_ordinal"] == 212]
    pos = cut["offset"]
    raw = chunk[pos:pos+cut["total_size"]]
    check(sha(raw) == CUT == cut["sha256"] and lo+pos == 0x532C04 and len(raw) == 3816, "cut drift")
    return names, tail, raw


def selectors(tail, names):
    # The leading 16 bytes are opaque, not a basis for reordering candidates.
    rd = nodes.Reader(tail, 0)
    result = {}
    for ix in range(225, 235):
        pos = 15348-len(tail)+rd.offset
        tag, name = rd.fixed(16).hex(), rd.string255()
        frames = 150 if ix <= 228 else 240
        n = {228: 3, 233: 4, 234: 4}.get(ix, 10)
        check([rd.i32() for _ in range(6)] == [0, 0, 0, 1, frames, n], "selector header")
        ids = tuple(rd.i32() for _ in range(n))
        check(len(set(ids)) == n and all(0 <= k < len(names) for k in ids), "choice reference")
        result[ix] = dict(slot=ix, type1_offset=hex(pos), tag=tag, target=name, frames=frames, ids=ids)
    check(rd.offset == len(tail), "unparsed choices")
    return result


def vector(word, mapping):
    # No Python negative indexing: -1 is an unresolved choice, not digit 9.
    return tuple(mapping[k]["ids"][i] if i >= 0 else None
                 for k, i in zip(ORDER, counter.choices(word), strict=True))


def bind(mapping, names):
    check(tuple(mapping[k]["target"] for k in ORDER) == counter.TARGETS, "mixed logical slot")
    check(mapping[234]["target"] == counter.TARGETS[0]+"_sub" and
          mapping[234]["ids"] == tuple(range(220, 224)), "wrong alternate")
    for i, k in enumerate(ORDER):
        for j, physical in enumerate(mapping[k]["ids"]):
            if k == 233:
                index, expected = 159+j, counter.TARGETS[0]+"_"+PLACES[j]
            else:
                index = 163+10*(i-1)+j
                expected = f"ac8050_tx_count_uwa_{PLACES[i-1]}_suji_{j:02d}"
            check(physical == index and names[physical] == expected, "mismatched physical target")


def verify_tree(raw, names, mapping):
    refs, fixed = inst.indices(raw, dict(event="ac8050_001", cut_frames=240))
    check(fixed == {209, 211} and refs == fixed.union(ORDER), "wrong cut membership")
    check(struct.unpack_from("<i", raw, 136)[0] == 38 and nodes.Reader(raw, 140).string255() == "通常画面"
          and struct.unpack_from("<i", raw, 200)[0] == 8 and nodes.Reader(raw, 204).string255() == "2DLayer"
          and struct.unpack_from("<3i", raw, 248) == (7, 0, 0), "wrong parent")
    result, start = [], 0x104
    for k in (209, 233, 232, 231, 230, 229, 211):
        target = names[k]+".z2d" if k in fixed else mapping[k]["target"]
        z = nodes.parse_node(raw, target, allow_keyed_float=True)
        digit = 229 <= k <= 232
        check(int(z["offset_hex"], 16) == start and z["node_type"] == 20 and z["child_count"] == 0
              and z["resource_index"] == -1 and z["motion_count"] == 1 and
              z["node_flags"] == [int(digit), 1, 0] and z["secondary_index"] == (4 if digit else -1)
              and z["secondary_name"] == ("null_keta_"+PLACES[k-229] if digit else "")
              and z["top_level_parameter_ids"] == [9, 11, 14, 16, 19, 21], "wrong leaf")
        offset = int(z["parameter_payload_end_offset_hex"], 16)
        fmt = "<4i7f4Bi"
        check(struct.unpack_from(fmt, raw, offset) == (6, 721154, 0, 1, 0, 239, 0, 239, 0, 239,
                                                     -1, 0, 2 if k == 209 else 3, 1, 0, k), "motion slot")
        result.append(dict(slot=k, target=target, leaf=hex(start), motion=hex(offset),
                           anchor=z["secondary_name"], first=0, last_inclusive=239, static=k in fixed))
        start = offset+struct.calcsize(fmt)
    check(start == 0xBFC and struct.unpack_from("<i", raw, start)[0] == 38, "unexpected eighth leaf")
    return result


def build(root):
    pins = {}
    layers, uses = geo.readback(root, pins, counter.OUT, devices.V524, ["LAYERS.csv", "COUNTERS.csv"])
    cuts, = geo.readback(root, pins, sc.OUT, V320, ["CUTS.csv"])
    deferred, = geo.readback(root, pins, guide.OUT, counter.V441, ["DEFERRED.csv"])
    event, = [z for z in deferred if z["event"] == counter.COUNTER]
    contexts = set(event["selectors"].split("|"))
    check(len(contexts) == len(uses) == 72 and contexts == {z["row"]+":7" for z in uses}
          and event["reason"] == "DYNAMIC_COUNTER" and event["secondary_sha256"] == CUT, "counter scope")
    pair = [z for z in cuts if z["family"] == "ac0912" and z["event"] == counter.COUNTER]
    check(len(pair) == 2 and {z["role"]: (z["scene"], z["cut"], z["cut_frames"], z["sha256"]) for z in pair}
          == {"primary": (counter.COUNTER, counter.COUNTER, "200", event["primary_sha256"]),
              "secondary": ("Uwanose", "ac8050_001", "240", CUT)}, "mixed cut")
    names, tail, raw = source(root, pins)
    mapping = selectors(tail, names)
    bind(mapping, names)
    tree = verify_tree(raw, names, mapping)
    check([z["target"] for z in layers] == list(counter.TARGETS), "callback order")
    choices = [dict(slot=k, target=z["target"], role=z["role"], callback=z["callback"],
                    choice=i, physical=p, host=names[p], observed=False)
               for k, z in zip(ORDER, layers, strict=True) for i, p in enumerate(mapping[k]["ids"])]
    seen = {vector(i, mapping) for i in range(65536)}
    check(len(seen) == 11000 and {v for row in seen for v in row if v is not None} ==
          {x["physical"] for x in choices} == set(range(159, 203)), "counter image")
    records = [dict(z, ids="|".join(map(str, z["ids"])), selected=k in ORDER) for k, z in mapping.items()]
    summary = dict(positions=len(uses), overlay="Uwanose", secondary="ac8050_001", primary_frames=200,
                   secondary_frames=240, logical=len(ORDER), physical=len(choices), synthetic_vectors=len(seen),
                   observed_values=0, alternate_layout=False, render_allowed=False, human_approved=False, upload=False,
                   scope="Table membership only. A -1 choice is unresolved. Neither display value, actual cut "
                         "duration, drawn pixels nor sound admission follow from resource membership.")
    return stages.policy.outputs(summary, pins, SELECTORS=records, LEAVES=tree, CHOICES=choices)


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
