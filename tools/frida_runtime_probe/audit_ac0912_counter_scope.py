"""Cross-check the five Uwanose selectors by event key, group, cut and local motion."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import struct
from zipfile import ZipFile

from . import audit_ac0912_counter_motion as motion
from . import audit_native416_request_lockframes as locks
from .audit_final_media_history import check, sha

geo, fam, stages, link = motion.geo, motion.fam, motion.stages, motion.link
gd, sc = link.gd, link.sc
OUT = "ac0912_counter_scope_v532_20261216"
BASE = link.counter.TARGETS
SUB = (BASE[0]+"_sub", *BASE[1:])
TARGETS = set(BASE + SUB)


def animation(block, strings, item):
    """Inventory only. In particular do not enable three-scene playback in the command reader."""
    tag, size, children = struct.unpack_from("<4sII", block)
    check(tag == b"EVT_" and size == len(block), "event size")
    pos, tags, names, targets = 12, Counter(), [], []
    for _ in range(children):
        tag, n = struct.unpack_from("<4sI", block, pos)
        check(tag in (b"ANIM", b"SND_", b"CTRL") and n >= 8 and n%4 == 0 and pos+n <= size, "child span")
        tags[tag] += 1
        if tag == b"ANIM":
            words = struct.unpack_from(f"<{n//4-2}I", block, pos+8)
            owner, k = words[:2]
            check(k in (1, 2, 3) and k+3 <= len(words) and strings[owner] == item["root"].encode(), "owner")
            count = words[2+k]
            check(len(words) == k+3+2*count and k == int(item["main_animation_count"]) and
                  count == int(item["overlay_count"]), "animation structure")
            names = [strings[i].decode("ascii") for i in words[2:2+k]]
            targets = [(strings[i].decode("ascii"), v) for i, v in zip(words[k+3::2], words[k+4::2], strict=True)]
        pos += n
    check(pos == size and tags[b"ANIM"] == 1 and tags[b"SND_"] == int(item["sound_count"]), "command counts")
    check(";".join(names) == item["main_animations"] and item["primary_animation"] in names and
          ";".join(f"{key}:{v}" for key, v in targets) == item["overlays"], "command index drift")
    keys = tuple(k for k, _ in targets)
    if not TARGETS.intersection(keys):
        return None
    check(keys in (BASE, SUB) and all(v == 0 for _, v in targets), "partial or different counter")
    return names, keys, tags[b"CTRL"]


def digit_hosts(name, shared):
    place = link.PLACES[0 if shared else BASE.index(name)-1]
    return [f"ac8050_tx_count_uwa_{place}_suji_{i:02d}" for i in range(10)]


def choices(group, record):
    names, tail = link.inst.declared(group, record)
    physical, count = struct.unpack_from("<II", group, 160)
    check(physical == len(names) == len(set(names)), "physical table")
    rd = link.nodes.Reader(tail, 0)
    selectors = {}
    for slot in range(physical, physical+count):
        rd.fixed(16)
        name = rd.string255()
        header = [rd.i32() for _ in range(6)]
        check(name not in selectors and header[:4] == [0, 0, 0, 1] and 0 < header[5] <= physical, "choice header")
        ids = tuple(rd.i32() for _ in range(header[5]))
        if name in TARGETS:
            # Unrelated navigation tables include -1. They are never dereferenced here.
            check(len(ids) == len(set(ids)) and all(0 <= i < physical for i in ids), "choice address")
            if name in (BASE[0], SUB[0]):
                suffix = "_sub" if name == SUB[0] else ""
                expected = [BASE[0]+"_"+k+suffix for k in link.PLACES]
            else:
                # Check the physical vector, not a presumed host derived from the logical suffix.
                expected = digit_hosts(name, shared=False)
                if [names[i] for i in ids] != expected:
                    expected = digit_hosts(name, shared=True)
            check(header[4] == 240 and [names[i] for i in ids] == expected, "different candidate list")
        selectors[name] = (slot, ids)
    check(rd.offset == len(tail) and set(BASE) <= selectors.keys(), "choice bounds")
    digits = [selectors[k][1] for k in BASE[1:]]
    shared = all(ids == digits[0] for ids in digits)
    check(shared == (SUB[0] not in selectors) and (shared or len(set().union(*digits)) == 40),
          "mixed digit tables")
    return names, selectors, shared


def motion_start(words, slot):
    first = int(words[4])
    check(first >= 0 and words == (6, 721154, 0, 1, *((first, first+239)*3), -1, 0, 3, 1, 0, slot),
          "counter motion")
    return first


def leaves(raw, targets, selectors):
    if not any(k.encode()+b"\x00" in raw for k in TARGETS):
        return []
    found = {k for k in TARGETS if k.encode()+b"\x00" in raw}
    check(set(targets) == found and all(raw.count(k.encode()+b"\x00") == 1 for k in found), "ambiguous counter")
    out = []
    for i, name in enumerate(targets):
        z = link.nodes.parse_node(raw, name, allow_keyed_float=True)
        anchor = "null_keta_"+link.PLACES[i-1] if i else ""
        check(z["node_type"] == 20 and z["motion_count"] == 1 and z["resource_index"] == -1 and
              z["node_flags"][:2] == [int(bool(i)), 1] and z["secondary_name"] == anchor and
              (z["secondary_index"] >= 0 if i else z["secondary_index"] == -1) and
              z["top_level_parameter_ids"] == [9, 11, 14, 16, 19, 21], "unexpected counter leaf")
        offset = int(z["parameter_payload_end_offset_hex"], 16)
        slot, ids = selectors[name]
        start = motion_start(struct.unpack_from("<4i7f4Bi", raw, offset), slot)
        out.append(dict(target=name, slot=slot, choices=len(ids), anchor=anchor, parent=z["secondary_index"],
                        node=z["offset_hex"], motion=hex(offset), flag=z["node_flags"][2], local_first=start))
    check(len({x["local_first"] for x in out}) == len({x["parent"] for x in out[1:]}) ==
          len({x["flag"] for x in out}) == 1, "disjoint tracks")
    return out


def interval(instance, local, frames, scene):
    check(instance >= 0 and 0 <= local < frames and scene == frames+instance, "scene boundaries")
    start = instance+local
    return dict(first=start, motion_end_exclusive=start+240, scene_end_exclusive=scene,
                shared_frames=min(240, frames-local), overhang=max(0, local+240-frames))


def inspect_group(chunk, family, origin, entries, native, old_cuts, tables):
    records = gd.parse_group_chunk(chunk)["records"]
    table, = [x for x in records if x["record_type"] == 1]
    physical, selectors, shared = choices(chunk, table)
    scenes = {x["name"]: x for x in records if x["record_type"] == 2}
    cuts = {x["type3_ordinal"]: x for x in records if x["record_type"] == 3}
    check(len(scenes) == struct.unpack_from("<I", chunk, 168)[0] == sum(x["record_type"] == 2 for x in records)
          and len(cuts) == sum(x["record_type"] == 3 for x in records), "non-unique scene/cut")
    for name in sorted(TARGETS.intersection(selectors)):
        slot, ids = selectors[name]
        for ordinal, index in enumerate(ids):
            tables["CHOICES"].append(dict(family=family, table_sha256=table["sha256"], target=name, slot=slot,
                                          ordinal=ordinal, physical=index, host=physical[index]))
    for item, digest, (names, targets, controls) in entries:
        event, key = item["primary_animation"], item["event_key"]
        if key in native:
            row = native[key]
            check((row["event"], row["family"], row["overlays"], int(row["primary_index"])) ==
                  (event, family, item["overlays"], names.index(event)), "native membership")
        hits = []
        for i, name in enumerate(names):
            scene = scenes[name]
            ref, = scene["scene_references"]
            cut = cuts[ref["type3_ordinal"]]
            pos, n = cut["offset"], cut["frame_count"]
            raw = chunk[pos:pos+cut["total_size"]]
            delta = ref["instance_offset_frames"]
            length = scene["presentation_frame_count"]
            check(cut["name"] == ref["target_name"] and n == ref["target_frame_count"] and
                  cut["scene_start_frame"] == 0 and cut["scene_end_frame_inclusive"]+1 == n and
                  n+delta == length and sha(raw) == cut["sha256"], "scene to cut")
            if key in native:
                old = old_cuts[event, name]
                check((old["sha256"], int(old["address"], 16), int(old["cut_offset"]), int(old["cut_frames"])) ==
                      (cut["sha256"], origin+pos, delta, n), "native scene binding")
            nodes = leaves(raw, targets, selectors)
            tables["SCENES"].append(dict(family=family, event=event, key=key, scene_index=i, scene=name,
                                         primary=name == event, scene_frames=length, scene_sha256=scene["sha256"],
                                         instance=delta, cut=cut["name"], frames=n, address=hex(origin+pos),
                                         cut_sha256=cut["sha256"], size=len(raw), counter=bool(nodes)))
            if nodes:
                hits.append((i, cut["name"], delta, nodes[0]["local_first"], n, length))
                tables["SLOTS"].extend(dict(family=family, event=event, scene=name, cut=cut["name"], **z)
                                       for z in nodes)
        (i, cut_name, delta, local, n, length), = hits
        tables["EVENTS"].append(dict(family=family, event=event, key=key, event_index=item["event_index"],
                                     event_sha256=digest, v320=key in native, scene_count=len(names), shared_digits=shared,
                                     primary_index=names.index(event), counter_index=i, counter_scene=names[i],
                                     counter_cut=cut_name, layout="sub" if targets == SUB else "regular",
                                     sounds=item["sound_count"], controls=controls, instance=delta, local_first=local,
                                     **interval(delta, local, n, length)))

def build(root):
    pins = {}
    refs = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]["events"]
    items = geo.pinned(pins, Path(refs["path"]), refs["sha256"])
    binary = link.resources(root, pins)
    old, cuts = geo.readback(root, pins, sc.OUT, link.V320, ["EVENTS.csv", "CUTS.csv"])
    native = {s["key"]: s for s in old}
    old_cuts = {(s["event"], s["scene"]): s for s in cuts}
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    with ZipFile(direct["apk"]) as apk:
        gb, gi = (apk.read("assets/"+k+".bin") for k in ("gdb", "gdb_add"))
        blocks, strings = locks.cmd.event_archive(apk.read("assets/EventCn.bin"), items)
    check(sha(gb) == direct["members"]["gdb"] and sha(gi) == direct["members"]["gdb_add"], "archive drift")
    starts = struct.unpack("<292I", gi)
    index = gd.archive_indices(gd.read_scene_group_names(binary), gd.read_gdb_archive_names(binary), starts, gb)
    matches = defaultdict(list)
    for item in items:
        block = blocks[item["event_key"]]
        anim = animation(block, strings, item)
        if anim:
            matches[item["root"]].append((item, sha(block), anim))
    tables = {k: [] for k in ("EVENTS", "SCENES", "SLOTS", "CHOICES")}
    for family in sorted(matches):
        start, end = starts[index[family]:index[family]+2]
        inspect_group(gb[start:end], family, start, matches[family], native, old_cuts, tables)
    hits = tables["EVENTS"]
    check(len(matches) == 45 and len(hits) == len({v["event"] for v in hits}) == 124 and
          Counter(v["layout"] for v in hits) == {"regular": 96, "sub": 28} and
          Counter(v["scene_count"] for v in hits) == {1: 28, 2: 95, 3: 1}, "event scope")
    check(len(tables["SCENES"]) == 221 and len(tables["SLOTS"]) == 620 and len(tables["CHOICES"]) == 2140
          and len({v["host"] for v in tables["CHOICES"]}) == 48, "resource boundaries")
    check(sum(v["v320"] for v in hits) == 28 and sum(v["instance"] > 0 for v in hits) == 3 and
          sum(v["local_first"] > 0 for v in hits) == 12 and sum(v["overhang"] > 0 for v in hits) == 18,
          "counter intervals")
    check({v["family"] for v in hits if v["shared_digits"]} ==
          {"ac5402", "ac5404", "ac5405", "ac5407", "ac5408"} and sum(v["shared_digits"] for v in hits) == 21,
          "alias scope")
    summary = dict(scanned=len(items), groups=len(matches), events=len(hits), v320_rows=len(native),
                   shared_digit_groups=5, shared_digit_events=21,
                   hits_in_v320=28, regular=96, alternate=28, single=28, double=95, triple=1,
                   distinct_resource_names=48, instance_delays=3, local_delays=12, beyond_scene=18,
                   scope="Declared local spans only. No timing propagation across events, live visibility, values, "
                         "audio, playback count, deduplication of clips or expansion of 416 delivery.",
                   render_allowed=False, human_approved=False, upload=False)
    return stages.policy.outputs(summary, pins, **tables)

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
