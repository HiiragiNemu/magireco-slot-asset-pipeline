"""Conditional scene queries using MainDir category, separate from the DirInfo lookup index."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import audit_native416_alternate_slots as base
from . import audit_native416_controller_categories as cat
from .audit_final_media_history import check, sha

geo, fam, stages = cat.geo, cat.fam, cat.stages
OUT = "native416_category_queries_v521_20261216"
V520 = "31339712F570A82302E11DDA1D6EAD67286E8F80DCF24467966B53D3E2E6554A"
# Fresh, stable categories. No 65 DirNo remap, no 119..125 or 138..141 global gates.
CASES = {
    "ac0906": (25, 31, 12, 0x43C7864), "ac0911": (30, 36, 14, 0x43C7864),
    "ac0912": (31, 37, 244, 0x43C78C0), "ac5101": (81, 141, 45, 0x43C7864),
    "ac0404": (13, 19, 28, 0x43C7864), "ac0913": (32, 38, 10, 0x43C7874),
    "ac4904": (116, 115, 247, 0x43C7874), "ac4908": (102, 119, 284, 0x43C7854),
    "ac4911": (109, 122, 26, 0x43C7B08), "ac5102": (82, 142, 180, 0x43C7B54),
}
BY_CATEGORY = {k: (n, pc) for k, _, n, pc in CASES.values()}
BUTTONS = ("282", "29a", "28c", "286", "dendan", "common_bit0")


def request(category, number, field, inputs=frozenset(), lower=False):
    """MainDir SetTrigger on a base-task witness without retention; number is one based."""
    check(type(category) is int and category in BY_CATEGORY and type(number) is int and
          1 <= number <= BY_CATEGORY[category][0] and type(field) is int and 0 <= field <= 6 and
          type(lower) is bool and isinstance(inputs, (set, frozenset)) and
          inputs <= set(BUTTONS+("2aa",)), "query domain")
    incoming = 5 if field == 6 and lower else field
    first, promote = "282" in inputs, "2aa" in inputs
    if category in (13, 25, 30, 81):
        return incoming
    if category == 82:
        return 7 if inputs.intersection(BUTTONS) else incoming
    if category in (31, 32, 116, 102):
        if first:
            return 7
        if category != 102 and promote and incoming <= 1:
            return 8 if category == 31 else 2
        return incoming
    check(category == 109, "unmodeled branch")
    if number <= 5:
        if not promote:
            return incoming
        return 8 if field in (5, 6) else 7
    if number == 21:
        return 2 if promote and incoming <= 1 else incoming
    if first:
        return 6
    if not promote:
        return incoming
    if number <= 20:
        return 7 if incoming < 5 else 8 if incoming == 5 else incoming
    return 2 if incoming <= 1 else incoming


def cases(category, number):
    # Representatives of OR-equivalent tests, not evidence that every state can coexist.
    masks = [set(), {"282"}, {"2aa"}, {"282", "2aa"}]
    if category == 82:
        masks += [{x} for x in BUTTONS[1:]]
    paths = []
    for field, (_, _, task) in base.witnesses().items():
        for lower in ([False, True] if field == 6 else [False]):
            incoming = base.base(task, lower=lower)
            check(incoming == (5 if lower else field), "incoming field")
            for mask in masks:
                dest = request(category, number, field, mask, lower)
                paths.append(dict(category=category, dir_no=number, task=task, field=field,
                                  demote=lower, incoming=incoming, inputs="|".join(sorted(mask)),
                                  requested=dest, observed=False))
    return paths


def band(category, number):
    if category != 109:
        return (category, 1)
    return (category, max(i for i in (1, 6, 21, 22) if number >= i))


def evaluate(pattern, grid, requests):
    c, number, idx = (int(pattern[k]) for k in ("category", "dir_no", "row"))
    check(number == idx+1 and grid and set(grid) <= set(range(9)), "grid key")
    targets = sorted({q["requested"] for q in requests})
    found = {i: cat.old.lookup(grid, i) for i in targets}
    basis = {cat.old.lookup(grid, i)[0] for i in range(7)}
    hit = {pos for pos, event in found.values() if event}
    check(basis-{None} <= hit <= grid.keys(), "fallback inconsistency")
    return [dict(family=pattern["family"], category=c, kind=int(pattern["kind"]), row=idx,
                 dir_no=number, col=i, event=event, in_base=i in basis, in_query=i in hit,
                 requested="|".join(str(q) for q in targets if found[q][0] == i),
                 state="BASE" if i in basis else "CONDITIONAL" if i in hit else "OTHER_PATH_REQUIRED",
                 observed=False, exclude=False) for i, event in sorted(grid.items())]


def build(root):
    pins = {}
    cats, patterns, scope = geo.readback(root, pins, cat.OUT, V520,
                                         ["CATEGORIES.csv", "PATTERNS.csv", "IMPACT.csv"])
    ref = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]
    routes = geo.pinned(pins, Path(ref["routes"]["path"]), ref["routes"]["sha256"])
    binary = Path(ref["binary"]["path"])
    check(sha(binary.read_bytes()) == ref["binary"]["sha256"] == geo.duo.abi.GAME, "controller identity")
    pins[str(binary)] = geo.duo.abi.GAME
    descriptors = {z["family"]: tuple(int(z[k], 0) for k in ("category", "kind", "rows", "target"))
                   for z in cats if z["family"] in CASES}
    check(descriptors == CASES, "category grid binding")
    groups = {z["family"]: z["group_v483"] for z in scope}
    tables = defaultdict(dict)
    for z in routes:
        kind, row, col = (int(z[k]) for k in ("kind", "row_index", "selector_raw"))
        check(col not in tables[kind, row], "duplicate input")
        tables[kind, row][col] = z["scene_name"]
    states, records, seen = {}, [], set()
    for p in patterns:
        if p["family"] not in CASES:
            continue
        category, kind, n, row = (int(p[k]) for k in ("category", "kind", "dir_no", "row"))
        key = band(category, n)
        check((category, kind) == CASES[p["family"]][:2] and
              0 <= row < CASES[p["family"]][2] and (kind, row) not in seen, "pattern binding")
        seen.add((kind, row))
        if key not in states:
            states[key] = cases(*key)
        records.extend(evaluate(p, tables[kind, row], states[key]))
    check(len(seen) == 1090 and len(records) == 3943 and len(states) == 13, "check scope")
    # Keep every position when several cells play the same event, even within one row.
    families, details = [], []
    for family, (category, kind, size, target) in CASES.items():
        subset = [z for z in records if z["family"] == family]
        counts = Counter(z["state"] for z in subset)
        all_events = {z["event"] for z in subset}
        via_base = {z["event"] for z in subset if z["in_base"]}
        hit = {z["event"] for z in subset if z["in_query"]}
        families.append(dict(family=family, category=category, kind=kind, target=hex(target),
                             group=groups[family], rows=size, cells=len(subset), events=len(all_events),
                             base_events=len(via_base), conditional_events=len(hit-via_base),
                             other_events=len(all_events-hit), conditional_cells=counts["CONDITIONAL"],
                             other_cells=counts["OTHER_PATH_REQUIRED"], playback_proven=False))
        for event in sorted(all_events):
            own = [z for z in subset if z["event"] == event]
            details.append(dict(family=family, event=event, group=groups[family], base=event in via_base,
                                conditional_only=event in hit-via_base, other_path=event not in hit,
                                visits=len(own), unaccounted=sum(not z["in_query"] for z in own),
                                drop=False, render_allowed=False))
    extra = {z["event"] for z in details if z["family"] in ("ac4908", "ac4911") and z["conditional_only"]}
    check(extra == {"ac4908_014"}, "conditional-only events")
    summary = dict(families=len(families), rows=len(seen), cells=len(records), events=len(details),
                   other_cells=sum(z["other_cells"] for z in families), other_events=sum(z["other_events"] for z in families),
                   conditional_only=sum(z["conditional_only"] for z in details),
                   watch_conditional_only=[z["event"] for z in details if z["group"] and z["conditional_only"]],
                   scope="Independent queries after base selection, stable fresh path. An addressable event does "
                         "not imply that every use of it, any field combination or clock is observed.",
                   render_allowed=False, human_approved=False, upload=False)
    return stages.policy.outputs(summary, pins, FAMILIES=families, STATES=[dict(z, band_start=k[1])
                                 for k, values in states.items() for z in values],
                                 POSITIONS=records, EVENTS=details)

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
