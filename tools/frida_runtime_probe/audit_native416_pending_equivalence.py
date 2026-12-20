"""Separate identical catalogue projections from matching named cut bodies and selector contexts."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct
import zipfile

from . import audit_native416_effect_overlap as overlap
from .audit_final_media_history import check, sha

geo, fam, matrix = overlap.geo, overlap.fam, overlap.matrix
OUT = "native416_pending_equivalence_v496_20261216"
GDB = "641C1B98353BF01365394F25E8B038A22B5F479AED0B536C88CC79AA0C9349D1"


def digest(value):
    return sha(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())


def name_words(name):
    """Both 32-bit words include the terminating NUL. Only verified labels can be masked."""
    a = b = 0
    for byte in name.encode("ascii") + b"\0":
        a, b = (31*a + byte) & 0xffffffff, (73*b + byte) & 0xffffffff
    return struct.pack("<II", a, b)


def cut_body(blob, row):
    start = int(row["address"], 16)
    check(0 <= start <= len(blob)-29, "cut offset")
    end = start+8+struct.unpack_from("<I", blob, start+4)[0]
    record = blob[start:end]
    check(start+29 < end <= len(blob) and record[:4] == b"GDB\x03" and sha(record) == row["sha256"],
          "cut extent or digest")
    name = row["cut"]
    data = name.encode("ascii") + b"\0"
    check(record[28] == len(data) and record[29:29+len(data)] == data and record[8:16] == name_words(name),
          "cut name or header")
    if row["role"] == "secondary":
        return record
    check(row["role"] == "primary" and name == row["event"] == row["scene"], "primary identity")
    # Keep offsets, length, terminating NUL and every unparsed byte. Never mask a secondary cut.
    return record[:8]+bytes(8)+record[16:29]+bytes(len(data)-1)+record[28+len(data):]


def projection(rows, exclude=""):
    ignored = set(("event family address scene cut "+exclude).split())
    return [{k: v for k, v in z.items() if k not in ignored} for z in rows]


def signature(scene, control, cuts, hosts, layers, sites, commands, slots):
    """Preserve occurrence order, including stop-only commands and pending controls."""
    check(control["family"] == scene["family"] and control["event"] == scene["event"] and
          control["render_allowed"] == "False", "event control join")
    return digest([scene["family"], control["dispatcher"], control["other_ctrl_hex"],
        projection([scene], "key info code routes"),
        [(c["role"], c["cut_offset"], c["cut_frames"], c["scene"] if c["role"] != "primary" else "")
         for c in cuts], projection(hosts), projection(layers), projection(sites, "cut_sha256"),
        projection(commands, "event_key event_info cn_index cn_offset"), projection(slots)])


def contexts(selectors):
    visits = defaultdict(list)
    for row in selectors:
        cells = [cell.split(":") for cell in row["assignments"].split("|")]
        check(len({int(c) for c, _ in cells}) == len(cells) == int(row["cells"])
              and len({e for _, e in cells}) == int(row["distinct_events"]), "selector shape")
        for col, event in cells:
            check(event.startswith(row["family"]+"_") and 0 <= int(col) <= 8, "selector scope")
            visits[event].append((row["row"]+":"+col, tuple((c, "<self>" if e == event else e)
                                                            for c, e in cells)))
    return visits


def read_tables(root, pins):
    families, events, selectors = geo.readback(root, pins, matrix.OUT, overlap.tail.V493,
                                              ["FAMILIES.csv", "EVENTS.csv", "SELECTORS.csv"])
    scope = geo.keyed(families, "family")
    layers, scenes, hosts, cuts = geo.readback(root, pins, matrix.SCENE, matrix.V320,
                                              ["LAYERS.csv", "EVENTS.csv", "HOSTS.csv", "CUTS.csv"])
    sites, inputs = geo.readback(root, pins, matrix.SOUND, matrix.V445, ["AUDIO_SITES.csv", "INPUTS.json"])
    cmds, controls = geo.readback(root, pins, matrix.CMD, matrix.V454, ["COMMANDS.csv", "EVENTS.csv"])
    slots, = geo.readback(root, pins, overlap.SLOTS, overlap.V459, ["BINDINGS.csv"])
    path = root/"native416_direct_callbacks_v288_20261212"/"DIRECT.json"
    direct = geo.pinned(pins, path, inputs[str(path)])
    with zipfile.ZipFile(direct["apk"]) as package:
        blob = package.read("assets/gdb.bin")
    check(sha(blob) == direct["members"]["gdb"] == GDB, "scene database changed")
    tables = [matrix.group(t, "event", scope) for t in (scenes, controls, cuts, hosts, layers, sites, cmds, slots)]
    universe = set(geo.keyed(events, "event"))
    check(all(set(t) == universe for t in tables[:3]) and all(set(t) <= universe for t in tables[3:]),
          "pending scope join")
    return families, events, selectors, blob, tables


def compare(events, selectors, blob, tables):
    scenes, controls, cuts, hosts, layers, sites, commands, slots = tables
    visits = contexts(selectors)
    check(set(visits) == set(scenes), "missing selector context")
    records, projected, variants = [], defaultdict(list), defaultdict(list)
    for row in events:
        event = row["event"]
        scene, = scenes[event]
        control, = controls[event]
        choices = visits[event]
        check(Counter(x[0] for x in choices) == Counter(row["selectors"].split("|"))
              and scene["routes"] == row["selectors"] and row["render_allowed"] == "False", "selector drift")
        meta = signature(scene, control, cuts[event], hosts[event], layers[event],
                         sites[event], commands[event], slots[event])
        bodies = [sha(cut_body(blob, c)) for c in cuts[event]]
        sig = digest([meta, bodies])
        context = digest(sorted((pos.split(":")[1], cells) for pos, cells in choices))
        result = dict(family=row["family"], event=event, selectors=row["selectors"], visits=len(choices),
            context=context, projection=meta, body_hashes="|".join(bodies), signature=sig,
            cuts=len(bodies), voice=int(row["voice"]), sources=row["sources"], issues=row["issues"],
            render_allowed=False, merge_allowed=False)
        projected[meta].append(result)
        variants[sig].append(result)
        records.append(result)
    return records, projected, variants


def classify(sets, split=False):
    for group in sets.values():
        n = len({v["signature"] for v in group})
        if len(group) < 2 or (split and n == 1):
            continue
        first = group[0]
        yield dict(family=first["family"], events="|".join(z["event"] for z in group),
            members=len(group), projection=first["projection"], body_variants=n,
            contexts=len({z["context"] for z in group}), has_voice=bool(first["voice"]),
            has_native_layer=bool(first["sources"]), selectors=sum(z["visits"] for z in group),
            disposition="KEEP_BODY_VARIANTS" if split else "CHECK_ROUTE_CONTEXT", merge_allowed=False)


def build(root):
    pins = {}
    families, events, selectors, blob, tables = read_tables(root, pins)
    records, projected, variants = compare(events, selectors, blob, tables)
    clusters, splits = list(classify(variants)), list(classify(projected, split=True))
    by_family = []
    for row in families:
        key = row["family"]
        selected = [z for z in records if z["family"] == key]
        check(len(selected) == int(row["events"]) and sum(z["visits"] for z in selected) == int(row["assignments"]),
              "family join")
        by_family.append(dict(family=key, state=row["state"], events=len(selected), sources_owned=row["owned"],
            selector_visits=row["assignments"], projections=len({z["projection"] for z in selected}),
            signatures=len({z["signature"] for z in selected}), clusters=sum(z["family"] == key for z in clusters),
            splits=sum(z["family"] == key for z in splits), merge_allowed=False))
    summary = dict(families=len(families), events=len(records), selector_rows=len(selectors),
        repeated_cell_rows=sum(z["distinct_events"] != z["cells"] for z in selectors),
        cuts=sum(z["cuts"] for z in records), gdb_sha256=GDB, projections=len(projected),
        projected_repeat_sets=sum(len(g) > 1 for g in projected.values()),
        splits=dict(Counter(z["family"] for z in splits)), signatures=len(variants),
        repeat_sets=len(clusters), repeat_members=sum(z["members"] for z in clusters),
        with_voice=sum(z["has_voice"] for z in clusters), distinct_contexts=sum(z["contexts"] > 1 for z in clusters),
        render_allowed=False, merge_allowed=False, human_approved=False, upload=False,
        scope="Comparable records, not finished media. Preserve every selector, control, event and source.")
    check((len(by_family), len(records), len(selectors), summary["cuts"], len(projected), len(splits),
           len(variants), len(clusters), summary["repeat_members"]) == (68, 2966, 3940, 3404, 2632, 19, 2651, 104, 419)
          and {z["events"] for z in clusters if z["family"] == "ac4904" and z["contexts"] == 2} ==
          {"ac4904_021|ac4904_022", "ac4904_034|ac4904_035"}, "recheck pending variants")
    return fam.stages.policy.outputs(summary, pins, FAMILIES=by_family, EVENTS=records,
                                     CLUSTERS=clusters, SPLITS=splits)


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
