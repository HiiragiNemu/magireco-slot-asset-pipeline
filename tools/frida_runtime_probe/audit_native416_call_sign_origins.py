"""Bind trigger flags to authored callSign records; a tag is not an audio/video event.

Historical reproduction only. Family-level trigger inferences are superseded by
v520r1/v521: the MainDir category is not the DirInfo lookup index. Do not use
these legacy trigger assignments as eligibility or timing evidence.
"""
import argparse
from bisect import bisect_right
from collections import Counter
from pathlib import Path
import re
import struct
from zipfile import ZipFile

from . import audit_native416_main_selector_paths as paths
from .audit_final_media_history import check, sha

geo, fam, stages = paths.geo, paths.fam, paths.stages
matrix = paths.contexts.matrix
sc = stages.sc
V462 = "E63140AFD3BF583895151672AF3846CC48E0B2606D9F89C7700DDD087012D8A0"
V498 = "19E2CBC2DBBF4E7AF8DD865B5DA20132F28DE73594059486BB23846D58D764BA"
OUT = "native416_call_sign_origins_v499_20261216"
TAGS = {"@CBS": 5, "@CG2": 7, "@CS1": 31, "@CCE": 35, "@CBL": 64}
HEADER = "83F0E9B7371AEB3DA94F0516FE7513786A3ED8F5EED51578B370C133359C8D20"


def signal(parent, pos, label, frames):
    # Type40/parameter 82. Mask only the single floating-point key and the 4 tag bytes.
    start = pos-117
    check(0 <= start and pos+7 <= len(parent) and parent[pos:pos+7] == label.encode("ascii")+bytes(3)
          and label in TAGS and sha(parent[start:start+80]+parent[start+84:pos]) == HEADER,
          "unknown tag header")
    frame, = struct.unpack_from("<f", parent, start+80)
    check(frame.is_integer() and 0 <= frame < frames, "tag outside cut")
    return int(frame)


def sources(root, pins):
    cb = sc.cb
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212"/"DIRECT.json", sc.DIRECT)
    refs = geo.pinned(pins, root/sc.COVER/"SUMMARY.json", sc.BASE)["inputs"]
    binary = Path(refs["binary"]["path"])
    geo.history.link(pins, binary, geo.duo.abi.GAME)
    routes = geo.pinned(pins, Path(refs["routes"]["path"]), refs["routes"]["sha256"])
    by_cut = stages.sel.grouped(routes, "scene_name")
    with ZipFile(direct["apk"]) as package:
        blocks = {k: package.read("assets/"+k+".bin") for k in ("gdb", "gdb_add", "z2d", "z2d_add")}
    check({k: sha(buf) for k, buf in blocks.items()} == direct["members"], "archive members")
    packed = cb.gd.read_gdb_archive_names(binary)
    gdb, zd = blocks["gdb"], blocks["z2d"]
    starts = struct.unpack("<292I", blocks["gdb_add"])
    index = cb.gd.archive_indices(cb.gd.read_scene_group_names(binary), packed, starts, gdb)
    callbacks, parsed = [], {}
    for tag in TAGS:
        for hit in re.finditer(tag.encode("ascii"), gdb):
            i = bisect_right(starts, hit.start())-1
            base, end = starts[i:i+2]
            family = packed[i]
            check(index[family] == i, "unmapped scene")
            if i not in parsed:
                parsed[i] = cb.gd.parse_group_chunk(gdb[base:end])["records"]
            recs = parsed[i]
            cut, = [z for z in recs if z["record_type"] == 3 and
                    base+z["offset"] <= hit.start() < base+z["offset"]+z["total_size"]]
            parent = base+cut["offset"]
            raw = gdb[parent:parent+cut["total_size"]]
            event = cut["name"]
            linked = [(z["name"], m["instance_offset_frames"]) for z in recs if z["record_type"] == 2
                      for m in z["scene_references"] if m["type3_ordinal"] == cut["type3_ordinal"]]
            visits = by_cut[event]
            check(linked == [(event, 0)] and sha(raw) == cut["sha256"] and visits and
                  all(z["base_name"] == family and z["route_status"] == "ok" for z in visits), "callback binding")
            frame = signal(raw, hit.start()-parent, tag, int(cut["frame_count"]))
            callbacks.append(dict(tag=tag, flag=TAGS[tag], family=family, cut=event, frame=frame,
                selector_refs="|".join(z["row_index"]+":"+z["selector_raw"] for z in visits),
                offset=hex(hit.start()), cut_sha256=cut["sha256"], observed=False))
    names = cb.z2.read_native_relative_name_table(binary, cb.z2.NAME_TABLE_OFFSET, cb.z2.NAME_COUNT)
    offsets = struct.unpack("<12084I", blocks["z2d_add"])
    check(len(set(names)) == len(names) == 12083 and offsets[0] == 0 and offsets[-1] == len(zd)
          and all(a < b for a, b in zip(offsets, offsets[1:])), "host table")
    children = []
    for tag in TAGS:
        for hit in re.finditer(tag.encode("ascii"), zd):
            i = bisect_right(offsets, hit.start())-1
            raw = zd[offsets[i]:offsets[i+1]]
            pos = hit.start()-offsets[i]
            check(pos >= 21 and raw[pos-21:pos] == bytes(4)+bytes.fromhex("253af8c0")+b"\x08callSign\0\x01\x03\x04"
                  and sc.mv.parse_z2d_header(raw)["filename"] == names[i]+".z2d", "child callback")
            children.append(dict(tag=tag, flag=TAGS[tag], host=names[i], index=i, offset=hex(hit.start()),
                                 sha256=sha(raw), observed=False))
    return callbacks, children


def prompt(row, key, media, cues):
    event = row["event"]
    check(key["host"] == row["host"] and key["sha256"] == row["sha256"] and row["role"] == "secondary"
          and row["cut_offset"] == row["start"] and row["status"] == "STRUCTURAL_KEY", "unbound button")
    effects = [x for x in cues if x["slot"] == "25"]
    voices = [x for x in cues if x["slot"] == "29"]
    effect, = effects
    check(len(voices) <= 1 and effect["host"] == row["host"] and effect["bus"] == "SE"
          and all(z["event"] == event and z["blocked"] == "False" and z["projected"] == z["nominal"]
                  and int(z["projected"]) == int(row["start"])*1600 for z in effects+voices)
          and all(z["bus"] == "VOICE" for z in voices), "button clock or role")
    check(len(media) == 2 and len({(z["xy"], z["height"], z["width"]) for z in media}) == 1
          and media[0]["width"] == "512" and all(z["identity"] for z in media), "button geometry")
    return dict(family=row["family"], event=event, scene=row["scene"], tag=key["tag"], host=row["host"],
        start=int(row["start"]), effect=effect["request"], prompt=voices[0]["request"] if voices else "",
        other_voice="|".join(z["request"]+":"+(z["projected"] or "UNBOUND") for z in cues
                             if z["bus"] == "VOICE" and z["slot"] != "29"),
        canvas=media[0]["width"]+"x"+media[0]["height"], xy=media[0]["xy"],
        sources="|".join(m["identity"] for m in media), cue_sha256=effect["source_sha256"],
        assign_voice_from_button=False, render_allowed=False)


def build(root):
    pins = {}
    paths_rows, = geo.readback(root, pins, paths.OUT, V498, ["PATHS.csv"])
    tags, = geo.readback(root, pins, stages.OUT, V462, ["TAGS.csv"])
    check({z["tag"]: int(z["flag"]) for z in tags if z["tag"] in TAGS} == TAGS, "tag ID")
    callbacks, children = sources(root, pins)
    names = geo.keyed(children, "host")
    hosts, layers = geo.readback(root, pins, matrix.SCENE, matrix.V320, ["HOSTS.csv", "LAYERS.csv"])
    src = paths.contexts.prior.overlap
    bindings, = geo.readback(root, pins, src.SLOTS, src.V459, ["BINDINGS.csv"])
    by_event = stages.sel.grouped(bindings)
    pictures = stages.sel.grouped(layers)
    shots = []
    for z in hosts:
        if z["family"] in paths.KINDS and z["host"] in names:
            same = [w for w in pictures[z["event"]] if w["host"] == z["host"] and w["role"] == z["role"]]
            shots.append(prompt(z, names[z["host"]], same, by_event[z["event"]]))
    index = geo.keyed(shots, "event")
    selected = []
    for z in paths_rows:
        cells = [x.split(":") for x in z["direct"].split("|")]
        hits = [(c, e) for c, e in cells if e in index]
        if hits:
            selected.append(dict(family=z["family"], row=z["row"], count=len(hits),
                assignments="|".join(c+":"+e for c, e in hits),
                signals="|".join(index[e]["tag"] for c, e in hits),
                audio="|".join(index[e]["prompt"] or "NO_SLOT_29" for c, e in hits),
                distinct_events=len({e for c, e in hits}), sequence_proven=False))
    check(Counter(x["tag"] for x in callbacks) == {"@CCE": 28, "@CS1": 2, "@CBS": 3} and
          Counter(x["tag"] for x in children) == {"@CBS": 8, "@CG2": 1, "@CBL": 2} and
          not any(z["family"] in paths.KINDS for z in callbacks) and len(index) == 26 and
          [(q["event"], q["other_voice"]) for q in shots if not q["prompt"]] ==
          [("ac4908_039", "7834:16000")] and index["ac4911_003"]["other_voice"] == "2760:UNBOUND"
          and len(selected) == 369, "signal coverage drift")
    summary = dict(gdb=Counter(z["tag"] for z in callbacks), z2d=Counter(z["tag"] for z in children),
        buttons=len(shots), button_rows=len(selected), prompt_calls=Counter(z["prompt"] or "NONE" for z in shots),
        entry_sites=[z["cut"] for z in callbacks if z["tag"] == "@CS1"],
        render_allowed=False, upload=False, human_approved=False,
        scope="Direct named records in four archive members. No ordering between owners; no claim that "
              "either flag fired or that a tag is the only writer. Button geometry is not the scene canvas.")
    return stages.policy.outputs(summary, pins, PARENT=callbacks, CHILD=children, BUTTONS=shots, ROWS=selected)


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
