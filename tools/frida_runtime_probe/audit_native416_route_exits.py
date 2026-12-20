"""Distinguish the game's cut tables, runtime configuration snapshots and editorial joins in 07/08."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import audit_native416_cycle_audio as cycles
from .audit_final_media_history import check, sha

geo, fam, mapping = cycles.geo, cycles.fam, cycles.mapping
units, audit = mapping.units, mapping.audit
OUT = "native416_route_exits_v579_20261216"
V578 = "E8040D99E37A11A90525D3F077DF254D36485C4DAA5FA064C7390EBFB3E771DE"
CAPTURE = "runtime_remaining_native416_scene_motion_v88_20260819"
BATCHES = {
    "ac7206": ("B", "079BA794DEFD18DDEEFE2D63C2B08EE5856013FC26BDF25CC40AAB5F40FE0003"),
    "ac7210": ("A", "6F7A4ED83B3CF24442A4B3F686DF434ECE77964FA5568362D9517A12C16487AC"),
}


def nodes(items):
    for n in items:
        check(n["local_time"] == n["calculated_time"] == 0 and n["time_remap_pointer"] is None
              and n["advance_enabled"] == n["calc_enabled"] == 1, "not an initial configuration")
        yield n
        yield from nodes(n["children"])


def control(raw, expected):
    if expected == "":
        check(raw["control_present"] is False and raw["lock_frame_raw"] is None
              and raw["lock_frame"] == 0 and raw["lock_frame_source"] == "fnRegist_default_when_control_object_missing",
              "unexpected control or assumed default")
        return "NO_CONTROL"
    check(raw["control_present"] is True and raw["lock_frame_raw"] == expected and raw["lock_frame"] == int(expected)
          and raw["lock_frame_source"] == "GBoss_control_element_parameter", "changed control value")
    return "CONTROL_"+expected


def observe(info, doc, cuts, hosts):
    key, scene, lock = info["event"], doc["scene_motion"], doc["lockframe"]
    check(scene["group_name"] == info["family"] and lock["event_code"] == scene["event_code"] == info["code"]
          and scene["scene_count"] == len(scene["scenes"]) == len(cuts), "scene identity")
    state = control(lock, info["control"])
    overlay = dict(pair.split(":") for pair in info["overlays"].split(";") if pair)
    taken, result = [], []
    for part in scene["scenes"]:
        check(len(part["cuts"]) == part["cut_count"] == 1, "unresolved scene cuts")
        c, = part["cuts"]
        z, = [z for z in cuts if z["scene"] == part["name"] and z["cut"] == c["cut_name"]]
        check(int(z["cut_offset"]) == c["instance_offset_frames"] and c["cut_start_frame"] == 0 and
              int(z["cut_frames"]) == c["cut_end_frame"]+1 and c["node_count"] == len(c["nodes"]),
              "cut clock mismatch")
        current = list(nodes(c["nodes"]))
        regular = counters = 0
        for n in current:
            if n["type"] != 20:
                continue
            host = n["name"].removesuffix(".z2d")
            motion, = [m for m in n["motions"] if m["is_z2d_motion"]]
            check(motion["key_count"] == len(motion["keys"]) == 1, "dynamic or missing key")
            point, = motion["keys"]
            if host in overlay:
                check(key == "ac7206_015" and part["name"] == "uwa" and int(overlay.pop(host)) == 0
                      and point["floats"] == [0, 239]*3+[-1] and point["flags"] == [0, 3, 1],
                      "not the separately registered counter")
                counters += 1
            else:
                h, = [h for h in hosts if (h["scene"], h["host"]) == (z["scene"], host)]
                check(h["status"] == "STRUCTURAL_KEY" and json.loads(h["fields"]) == point["floats"]
                      and json.loads(h["flags"]) == point["flags"] and h not in taken, "motion key mismatch")
                taken.append(h)
                regular += 1
        result.append(dict(event=key, scene=z["scene"], cut=z["cut"], role=z["role"], offset=z["cut_offset"],
                           frames=z["cut_frames"], control=state, nodes=len(current), matched=regular,
                           counters=counters, exit_observed=False, scene_sha256=z["sha256"]))
    check(len(taken) == len(hosts) and not overlay and {q["scene"] for q in result} == {q["scene"] for q in cuts},
          "unmapped scene, counter or host")
    return result


def visits(routes, editorial, deferred):
    result = []
    for route in routes:
        path, positions = route["path"].split(">"), json.loads(route["selectors"])
        check(len(path) == len(positions) and positions == sorted(set(positions)) and
              [e for e in path if e in editorial] == [e for e in editorial if e in path] and
              [e for e in path if e not in editorial] == [t.split(":")[0] for t in route["deferred"].split("|") if t],
              "unaccounted selector")
        for i, event in enumerate(path):
            nxt = path[i+1] if i+1 < len(path) else ""
            adjacent = editorial.get(event, "")
            if event in deferred:
                reason = "DEFERRED_ORIGIN"
            elif not nxt:
                reason = "ROW_END"
            elif nxt in deferred:
                reason = "DEFERRED_TARGET"
            elif nxt == adjacent:
                reason = "ALSO_EDIT_NEIGHBOUR"
            else:
                reason = "OTHER_ROW_SUCCESSOR"
            result.append(dict(group=route["group"], row=route["row"], col=positions[i], event=event,
                               next_col=positions[i+1] if nxt else "", next_populated=nxt,
                               editorial=adjacent, relation=reason, elapsed_known=False))
    return result


def build(root):
    pins = {}
    clocks, routes, aliases = geo.readback(root, pins, units.OUT, audit.V411,
                                            ["BASE_CLOCKS.csv", "ROUTES.csv", "REPEATED_SOURCES.csv"])
    cuts, hosts, info, layers = geo.readback(root, pins, units.audit.cz.sc.OUT, units.audit.cz.V320,
                                             ["CUTS.csv", "HOSTS.csv", "EVENTS.csv", "LAYERS.csv"])
    spans, = geo.readback(root, pins, cycles.OUT, V578, ["INTERVALS.csv"])
    events = {q["event"]: q for q in info if q["family"] in BATCHES}
    snapshots, links, joins = [], [], []
    for family, (tag, h) in BATCHES.items():
        doc = geo.pinned(pins, root/CAPTURE/f"BATCH_{tag}_RUNTIME_SCENE_AND_LOCKFRAME.json", h)
        for e, item in events.items():
            if item["family"] == family:
                snapshots.extend(observe(item, doc["events"][e], [z for z in cuts if z["event"] == e],
                                         [z for z in hosts if z["event"] == e]))
    chosen = geo.keyed(clocks, "event")
    deferred = events.keys()-chosen.keys()
    check(deferred == {"ac7206_015", "ac7210_006", "ac7210_007", "ac7210_008"}, "unexpected inventory")
    for g in ("7", "8"):
        order = [x["event"] for x in clocks if x["group"] == g]
        following = dict(zip(order, order[1:]+[""], strict=True))
        links.extend(visits([t for t in routes if t["group"] == g], following, deferred))
        for event in order:
            rows = [z for z in links if z["event"] == event]
            target = following[event]
            check({(int(z["row"]), z["col"]) for z in rows} ==
                  {tuple(map(int, x.split(":"))) for x in events[event]["routes"].split("|")}, "missing visit")
            joins.append(dict(group=g, event=event, edit_next=target, visits=len(rows),
                              match=sum(z["relation"] == "ALSO_EDIT_NEIGHBOUR" for z in rows),
                              row_end=sum(not z["next_populated"] for z in rows),
                              options="|".join(sorted({z["next_populated"] for z in rows if z["next_populated"]})),
                              cut=chosen[event]["cut"], edit=chosen[event]["edited"],
                              unique_beyond=chosen[event]["unique_outside_cut"], playback_proven=False))
    affected = {z["event"] for z in spans}
    focus = [v for v in links if v["event"] in affected]
    check(len(focus) == 26 and Counter(z["event"] for z in focus if not z["next_populated"])
          == {"ac7206_007": 2, "ac7206_013": 2} and
          {z["next_populated"] for z in focus if z["event"] == "ac7210_002"} == {"ac7210_003"}
          and {z["next_populated"] for z in focus if z["event"] == "ac7206_001"}
          == {f"ac7206_{i:03d}" for i in range(3, 9)}, "different exit controls")
    pair, = [z for z in aliases if z["first"] == "patch:1526" and z["second"] == "patch:1527"]
    layers = [q for q in layers if q["event"] == q["host"] == "ac7210_002"
              and q["identity"] in (pair["first"], pair["second"])]
    check([(z["element"], z["identity"], int(z["first"]), int(z["end"])) for z in layers] ==
          [("0x70000002", "patch:1526", 120, 150), ("0x70000003", "patch:1527", 150, 180)]
          and pair["frames"] == "30", "lost authored repetition")
    shared = [dict(element=q["element"], identity=q["identity"], name=q["source"], first=q["first"],
                   end=q["end"], raw_sha256=pair["raw_sha256"], decoder_reset_observed=False) for q in layers]
    check(len(links) == 114 and len(events) == 23 and len(snapshots) == 27 and len(joins) == 19
          and {v["event"] for v in snapshots if v["control"] != "NO_CONTROL"} == {"ac7210_003"}
          and sum(z["nodes"] for z in snapshots if z["event"] in affected) == 25, "configuration census")
    result = dict(events=len(events), visits=len(links), routes=len(routes), scenes=len(snapshots),
                  nodes=sum(z["nodes"] for z in snapshots), keys=sum(z["matched"] for z in snapshots),
                  counters=sum(z["counters"] for z in snapshots), affected_visits=len(focus),
                  affected_relations=dict(Counter(z["relation"] for z in focus)),
                  joins=sum(bool(x["edit_next"]) for x in joins), also_adjacent=sum(bool(x["match"]) for x in joins),
                  render_allowed=False, human_approved=False, upload=False,
                  scope="Configured keys and next populated selectors, not observed elapsed time or native adjacency.")
    return fam.stages.policy.outputs(result, pins, SCENES=snapshots, VISITS=links, EDITS=joins, ROCKET=shared)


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
