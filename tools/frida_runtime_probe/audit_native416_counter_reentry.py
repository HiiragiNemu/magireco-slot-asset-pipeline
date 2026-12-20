"""Audit per-position counter re-registration on fresh, unretained MainDir requests."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import audit_native416_counter_neighbours as prior
from .audit_final_media_history import check, sha

geo, fam, stages, link, scope, reg = prior.geo, prior.fam, prior.stages, prior.link, prior.scope, prior.reg
cat, query = reg.query.cat, reg.query
OUT = "native416_counter_reentry_v537_20261216"
V536 = "E152041C667DFD14EDA17E536844CC68093EFAB9C18E8D6892D5F2F69F87DDE5"
V503 = "FED2F5D605767B8526438F76CA95635951E642F4284C35712700619AF232330E"
TRIGGER = "F24B0AB5E8F4859E2E1AC9B17D061501E6021254EAF24C4851C8A344492F0B86"
# v521 has one or more representatives for each of the five verified dispatch paths.
# The shared tails (except 109) make no further family or pattern test after entry.
BODIES = {0x43C7854: 102, 0x43C7864: 13, 0x43C7874: 32, 0x43C78C0: 31, 0x43C7B08: 109}


def witnesses(target, category, number):
    check(target in BODIES and (target == 0x43C7B08) == (category == 109) and number >= 1,
          "unknown request path")
    rep = BODIES[target]
    cases = query.cases(rep, number if rep == 109 else 1)
    groups = defaultdict(list)
    for z in cases:
        # Keep distinct fields even if lower maps field 6 to incoming 5.
        groups[z["requested"]].append(f'{z["field"]}>{z["incoming"]}:{z["inputs"] or "-"}')
    check(len(cases) == 32 and len({m for path in groups.values() for m in path}) == 32, "witness grid")
    return dict(sorted(groups.items()))


def read_tables(root, pins):
    columns, successors = geo.readback(root, pins, prior.OUT, V536, ["CELLS.csv", "SUCCESSORS.csv"])
    cats, patterns, anchors = geo.readback(root, pins, cat.OUT, query.V520,
                                          ["CATEGORIES.csv", "PATTERNS.csv", "ANCHORS.csv"])
    positions, = geo.readback(root, pins, query.OUT, reg.V521, ["POSITIONS.csv"])
    guide, = geo.readback(root, pins, reg.OUT, prior.base.delivery.V533, ["REGISTRATION.csv"])
    locks, = geo.readback(root, pins, reg.locks.OUT, V503, ["LOCKS.csv"])
    trigger, = [z for z in anchors if z["scope"] == "trigger"]
    ref = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]["binary"]
    binary = Path(ref["path"])
    with binary.open("rb") as stream:
        check(sha(stream.read()) == ref["sha256"] == geo.duo.abi.GAME, "controller identity")
        stream.seek(0)
        elf = cat.ELFFile(stream)
        def read(start, end):
            stream.seek(next(elf.address_offsets(start, end-start)))
            return stream.read(end-start)
        jump = read(0x1571D24, 0x1571D24+238)
        check(sha(jump) == cat.old.SWITCH and sha(read(*cat.SPANS["trigger"])) == trigger["sha256"] == TRIGGER,
              "trigger path drift")
    pins[str(binary)] = geo.duo.abi.GAME
    descriptors = geo.keyed(cats, "family")
    by_pattern = {(z["family"], int(z["row"])): z for z in patterns}
    bound_locks = geo.keyed(locks, "event")
    grids, controls = defaultdict(dict), defaultdict(dict)
    for z in columns:
        family, n, col = z["family"], int(z["row"]), int(z["col"])
        key, event = (family, n), z["event"]
        desc, p = descriptors[family], by_pattern[key]
        check(col not in grids[key] and int(p["dir_no"]) == n+1 and
              desc["kind"] == p["kind"] == z["kind"] and desc["category"] == p["category"] and
              cat.dispatch(jump, int(desc["category"])) == int(desc["target"], 16), "selector binding")
        grids[key][col] = event
        if z["control"]:
            lock = bound_locks[event]
            check(lock["lock_counter"] == z["control"] and z["key"] == lock["key"] and
                  f"{n}:{col}" in lock["refs"].split("|"), "request marker mismatch")
            controls[key][col] = int(z["control"])
    return descriptors, grids, controls, successors, positions, guide


def visit(hit, seq):
    """Use a column, not event name, to choose the registration occurrence."""
    c = int(hit["col"])
    if not seq or seq[-1][0] < c:
        return "ABSENT"
    check(any(i == c and name == hit["event"] for i, name, _ in seq), "counter skipped")
    if seq[-1][0] == c:
        return "FINAL_IF_CHANGED"
    if hit["next_col"] == "" or int(hit["next_col"]) > seq[-1][0]:
        return "SCENE_ONLY_UNTOUCHED"
    j, name = int(hit["next_col"]), hit["next_event"]
    check(c < j and any(i == j and s == name for i, s, _ in seq), "successor skipped")
    return "SAME_EVENT_REENTRY" if hit["event"] == name else "OTHER_ROOT_REPLACES"


def grid_cases(desc, idx, row, controls, targets, old, guide):
    family = desc["family"]
    category, target = int(desc["category"]), int(desc["target"], 16)
    answers = witnesses(target, category, idx+1)
    active, results = defaultdict(list), []
    for asked, masks in answers.items():
        seq = reg.locks.initial(row, asked)
        end, name = (seq[-1][:2] if seq else ("", ""))
        if seq:
            active[end].append(str(asked))
        if family == "ac0912":
            check(guide[idx, asked]["effective"] == str(end) and guide[idx, asked]["event"] == name and
                  int(guide[idx, asked]["witnesses"]) == len(masks), "guide query changed")
        for hit in targets:
            state = visit(hit, seq)
            if state == "ABSENT":
                continue
            c = int(hit["col"])
            markers = "|".join(f"{i}:{controls[i]}" for i, _, _ in seq if i < c and i in controls)
            results.append(dict(family=family, category=category, kind=desc["kind"], target=desc["target"],
                                row=idx, col=c, event=hit["event"], layer=hit["layer"], asked=asked,
                                effective=end, final_event=name, role=state, witnesses=";".join(masks),
                                registered="|".join(f"{i}:{s}" for i, s, _ in seq), prior_markers=markers,
                                observed=False, playback_proven=False))
    if family in query.CASES:
        for i, event in row.items():
            pos = old[family, idx, i]
            check(pos["event"] == event and pos["requested"] == "|".join(active[i]), "v521 disagreement")
    return results, len(answers)


def build(root):
    pins = {}
    descriptors, grids, controls, successors, positions, guide = read_tables(root, pins)
    old = {(z["family"], int(z["row"]), int(z["col"])): z for z in positions}
    prev = {(int(z["row"]), int(z["asked"])): z for z in guide}
    by_row = defaultdict(list)
    for hit in successors:
        by_row[hit["family"], int(hit["row"])].append(hit)
    check(len(grids) == 937 and by_row.keys() == grids.keys(), "counter row coverage")
    records, items, total = [], [], 0
    for (family, n), row in sorted(grids.items()):
        targets = by_row[family, n]
        traces, count = grid_cases(descriptors[family], n, row, controls[family, n], targets, old, prev)
        total += count
        records.extend(traces)
        for hit in targets:
            visits = [z for z in traces if z["col"] == int(hit["col"])]
            final = [str(z["asked"]) for z in visits if z["role"] == "FINAL_IF_CHANGED"]
            other = [z for z in visits if z["role"] != "FINAL_IF_CHANGED"]
            check(final and len({z["role"] for z in other}) <= 1, "unexpected counter role")
            state = (other[0]["role"] if other else
                     "OTHER_PATH_REQUIRED" if hit["next_col"] else "NO_LATER_DEFINITION")
            items.append(dict(**hit, active_if_changed="|".join(final), later_status=state,
                              scene_only="|".join(str(z["asked"]) for z in other), playback_proven=False))
    histogram = Counter(z["later_status"] for z in items)
    unresolved = [z for z in items if z["later_status"] == "OTHER_PATH_REQUIRED"]
    check(total == 7533 and len(items) == 1013 and len(records) == 1329 and histogram ==
          {"NO_LATER_DEFINITION": 872, "SAME_EVENT_REENTRY": 76, "OTHER_ROOT_REPLACES": 60,
           "OTHER_PATH_REQUIRED": 5} and [(z["family"], int(z["row"])) for z in unresolved] ==
          [("ac4911", i) for i in range(21, 26)], "coverage changed")
    by_role = Counter(z["role"] for z in records)
    check(by_role == {"FINAL_IF_CHANGED": 1178, "SAME_EVENT_REENTRY": 76, "OTHER_ROOT_REPLACES": 75},
          "request counts")
    summary = dict(families=len({f for f, _ in grids}), rows=len(grids), distinct_row_queries=total,
                   positions=len(items), counter_visits=len(records), by_position=dict(histogram),
                   by_query=dict(by_role), observed=0, render_allowed=False, human_approved=False, upload=False,
                   scope="Conditional MainDir projection only, including auxiliary rows. No override, retention, "
                         "replay or rejected registration. Markers are not dwell times. Re-entry is not proof of "
                         "a second visible scene. No claims about time, playback, drawing or termination.")
    return stages.policy.outputs(summary, pins, POSITIONS=items, VISITS=records, OPEN=unresolved)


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
