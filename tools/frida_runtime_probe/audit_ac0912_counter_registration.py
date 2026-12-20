"""Audit fresh registration of guide rows, including non-final scene-only work."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from . import audit_ac0912_counter_scope as scope
from . import audit_native416_category_queries as query
from .audit_final_media_history import check, sha

geo, fam, stages, link = scope.geo, scope.fam, scope.stages, scope.link
locks, counter, motion = scope.locks, link.counter, scope.motion
OUT = "ac0912_counter_registration_v533_20261216"
V521 = "9864DA09DFADCC6C08186A51D244F6DB6C59F74B41942296BB6B0DEFEBDEB104"
V531 = "A34922FECED766735641F0F2C3A5DC76CEDDB9BDAF6AC154A620955E2237368E"
V532 = "78E96966622251D3A797AC7C7BA90FE235EC0BCDAD11DF42A4101004C44DCDA6"


def paired_rows(rows):
    by_row = {int(z["row"]): z for z in rows}
    check(len(rows) == len(by_row) == 244 and set(by_row) == set(range(244)), "missing guide rows")
    for i in range(122):
        first, second = by_row[i], by_row[i+122]
        check(not first["slot_0"] and not first["slot_8"] and not second["slot_1"] and
              first["slot_1"] == second["slot_8"] == first["entry"] and second["slot_0"] == "ac0912_191"
              and all(first[k] == second[k] for k in ("panel", "entry", "title", "wheel", "result", "lock_frame",
                                                      *(f"slot_{i}" for i in range(2, 8)))), "unpaired guide row")
    return by_row


def slots(row):
    return {i: row[f"slot_{i}"] for i in range(9) if row[f"slot_{i}"]}


def arrivals(row):
    table = slots(row)
    for asked in range(9):
        trace = locks.initial(table, asked)
        final, name = locks.alt.paths.lookup(table, asked)
        check((not trace and final is None) or (trace and trace[-1] == (final, name, "ACTIVE_IF_CHANGED")
              and all(s == "SCENE_ONLY" for _, _, s in trace[:-1])), "final lookup disagrees")
        yield dict(row=int(row["row"]), asked=asked, effective="" if final is None else final, event=name,
                   scene_only="|".join(s for _, s, _ in trace[:-1]),
                   counter=next((mode for _, s, mode in trace if s == counter.COUNTER), "ABSENT"),
                   observed=False), trace


def clocks(root, pins):
    fixed, = geo.readback(root, pins, scope.sc.OUT, link.V320, ["HOSTS.csv"])
    local, = geo.readback(root, pins, motion.OUT, V531, ["LOCAL.csv"])
    hosts, = geo.readback(root, pins, motion.layers.OUT, motion.V528, ["HOSTS.csv"])
    slots_, events, scenes = geo.readback(root, pins, scope.OUT, V532, ["SLOTS.csv", "EVENTS.csv", "SCENES.csv"])
    own = [z for z in slots_ if z["event"] == counter.COUNTER]
    event, = [z for z in events if z["event"] == counter.COUNTER]
    check((event["instance"], event["local_first"], event["sounds"], event["controls"]) == ("0",)*4
          and tuple(z["target"] for z in own) == scope.BASE and all(z["local_first"] == "0" for z in own),
          "counter dispatch")
    check([(z["scene"], z["frames"], z["counter"]) for z in scenes if z["event"] == counter.COUNTER] ==
          [(counter.COUNTER, "200", "False"), ("Uwanose", "240", "True")], "declarations")
    check(len(hosts) == 44 and {(z["frames"], z["loop_frame"]) for z in hosts} == {("240", "120")},
          "choice loop shape")
    bg, fx = [z for z in fixed if z["event"] == counter.COUNTER]
    check((bg["host"], fx["host"]) == ("ac8050_ef_bg_uwa_01", "ac8050_uwa_impact_ef"), "fixed hosts")
    def simulate(z):
        return link.guide.action.cz.br.movie_clock(json.loads(z["fields"]), json.loads(z["flags"]),
                                                   int(z["frames"]), int(z["loop"]), 361)
    background, impact = simulate(bg), simulate(fx)
    check(background == [f%240 for f in range(361)] and
          impact == [f if f < 240 else 120+f%120 for f in range(361)], "unexpected loop")
    positions = {(int(z["digits"]), int(z["local_frame"])): z for z in local}
    check(len(positions) == len(local) == 960, "layout aliases")
    return [dict(elapsed=f, inside_primary=f < 200, inside_secondary=f < 240,
                 background_if_continued=background[f], impact_if_continued=impact[f],
                 layout_if_continued=impact[f], scale_x=positions[4, impact[f]]["scale_x"],
                 four_digit_x=positions[4, impact[f]]["position_x"], observed=False) for f in range(361)]


def build(root):
    pins = {}
    routes, pending = geo.readback(root, pins, link.guide.OUT, counter.V441, ["ROUTES.csv", "DEFERRED.csv"])
    mapped = paired_rows(routes)
    positions, = geo.readback(root, pins, query.OUT, V521, ["POSITIONS.csv"])
    proof = locks.native(link.resources(root, pins))
    uses, = geo.readback(root, pins, counter.OUT, link.devices.V524, ["COUNTERS.csv"])
    ref = {(int(z["row"]), int(z["col"])): z for z in positions if z["family"] == "ac0912"}
    check(len(ref) == 998 == sum(len(slots(z)) for z in routes) and
          {int(z["row"]) for z in uses} == {i for i, z in mapped.items() if z["slot_7"] == counter.COUNTER}
          and len(uses) == 72, "guide scope")
    held = {z["event"] for z in pending}
    check(len(held) == 5, "unexpected auxiliaries")
    traces, cells = [], []
    for i, z in sorted(mapped.items()):
        masks = query.cases(31, i+1)
        check({x["requested"] for x in masks} == set(range(9)), "request witnesses")
        by_slot = defaultdict(list)
        for out, seq in arrivals(z):
            direct = [x for x in masks if x["requested"] == out["asked"]]
            traces.append(dict(**out, witnesses=len(direct), witness_masks=";".join(
                f'{x["incoming"]}:{x["inputs"]}' for x in direct)))
            for col, event, mode in seq:
                by_slot[col, mode].append(out["asked"])
        for col, name in sorted(slots(z).items()):
            hit = ref[i, col]
            active = by_slot[col, "ACTIVE_IF_CHANGED"]
            scene = by_slot[col, "SCENE_ONLY"]
            check((hit["category"], hit["kind"], int(hit["dir_no"]), hit["event"]) == ("31", "37", i+1, name)
                  and hit["requested"] == "|".join(map(str, active)) and not set(active).intersection(scene),
                  "cross-check with v521")
            cells.append(dict(row=i, col=col, event=name, deferred=name in held,
                              active_if_changed=hit["requested"], scene_only="|".join(map(str, scene)),
                              observed=False))
    counts = Counter((s["asked"], s["counter"]) for s in traces if s["counter"] != "ABSENT")
    check(counts == {(7, "ACTIVE_IF_CHANGED"): 72, (8, "ACTIVE_IF_CHANGED"): 36, (8, "SCENE_ONLY"): 36}
          and len(traces) == 2196 and len(cells) == 998 and sum(z["deferred"] for z in cells) == 266,
          "unexpected auxiliary visits")
    summary = dict(pairs=122, rows=len(routes), cells=len(cells), held_cells=266, cases=len(traces),
                   requested_7_active=72, requested_8_active=36, requested_8_scene_only=36, sites=len(proof),
                   scope="Fresh registration only. No overrides, retained state or replay. Non-final scenes do "
                         "not imply direct audio or silence. Elapsed clocks assume independent continuation; "
                         "neither visibility nor selection nor natural stop is proven.",
                   render_allowed=False, human_approved=False, upload=False)
    return stages.policy.outputs(summary, pins, REGISTRATION=traces, CELLS=cells, CLOCKS=clocks(root, pins), SITES=proof)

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
