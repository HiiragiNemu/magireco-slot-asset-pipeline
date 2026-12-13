"""Compare native selector paths with the v23 chapter order. Index only, never a playback claim."""
import argparse
from collections import Counter, defaultdict
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from . import audit_native416_branch_edits as branch
from . import audit_native416_request_policy as policy
from . import build_native416_review_coverage as coverage
from .audit_final_media_history import check, sha

geo, history, sc = branch.geo, branch.history, branch.sc
ass, old, hub = branch.ass, branch.old, branch.ass.hub
census = branch.lp.index.release
OUT = "native416_release_order_v376_20261213"
WATCH = "F219A4B27B5FFFF1200FFE7534F4E869712478B9A3724170C19A6DE71B822F01"
HELD = {1, 2, 3, 5, 23, 24, 25, 26, 27, 28}
LOOP = "ac0915_001"


def graph_status(paths):
    if not paths:
        return "NO_TABLE", ""
    edges = TopologicalSorter()
    for path in paths:
        check(path, "empty selector row")
        for left, right in zip(path, path[1:]):
            edges.add(right, left)
    try:
        edges.prepare()
    except CycleError as exc:
        return "CYCLE", ">".join(exc.args[1])
    return ("MULTI" if any(len(p) > 1 for p in paths) else "SINGLE_ONLY"), ""


def table_scope(root, pins):
    refs = geo.pinned(pins, root/sc.COVER/"SUMMARY.json", sc.BASE)["inputs"]
    catalog = geo.pinned(pins, root/census.CENSUS/"FAMILIES.csv", census.FAMILIES)
    book = geo.keyed(catalog, "family")
    binary = Path(refs["binary"]["path"])
    history.link(pins, binary, geo.duo.abi.GAME)
    check(refs["binary"]["sha256"] == geo.duo.abi.GAME and refs["routes"]["sha256"] == branch.bg.TABLE,
          "different game or route source")
    native, _ = policy.binding(binary)
    routes = ass.ref(pins, refs["routes"])
    by_kind = defaultdict(list)
    for x in routes:
        by_kind[int(x["kind"])].append(x)
    check(set(by_kind) == set(range(290)), "missing direction table")
    matrices = policy.grids(binary, by_kind)
    grids = []
    for k in sorted(matrices):
        grid = matrices[k]
        cols = len(grid[0])
        check(all(any(row) for row in grid) and cols == (10 if k in (286, 289) else 9), "unexpected width")
        grids.append(dict(kind=k, rows=len(grid), columns=cols, nonempty=len(by_kind[k]),
                          slots=len(grid)*cols, code_grid_sha256=sha(history.json_bytes(grid))))
    owners = coverage.owner_dispatch(routes, book)
    dispatch = set(book) | set(owners)
    events = sc.routed_events(routes, ass.ref(pins, refs["events"]), dispatch)
    parts = defaultdict(lambda: defaultdict(list))
    for x in routes:
        key = x["base_name"]
        if key in dispatch:
            parts[owners.get(key, key)][int(x["row_index"])].append(x)
    check(set(book)-parts.keys() == {"ac7111"}, "unreviewed owner")
    scope, tables = [], {}
    for f, item in sorted(book.items()):
        rows = parts[f]
        check(set(rows) == set(range(int(item["route_rows"]))), "sparse rows")
        paths = []
        ordered = []
        kinds = set()
        for j in range(len(rows)):
            cells = sorted(rows[j], key=lambda x: int(x["selector_raw"]))
            first = cells[0]
            k = int(first["kind"])
            kinds.add(k)
            path = [x["scene_name"] for x in cells]
            selectors = [int(x["selector_raw"]) for x in cells]
            check(all(int(x["kind"]) == k and events[x["scene_name"]]["kind"] == k for x in cells)
                  and selectors == [i for i, code in enumerate(matrices[k][j]) if code], "missing stage")
            paths.append(path)
            ordered.append(dict(row=j, kind=k, selectors=selectors, events=path))
        tables[f] = ordered
        tokens = [e for p in paths for e in p]
        check(len(kinds) <= 1 and len(tokens) == int(item["selector_cells"])
              and len(set(tokens)) == int(item["event_codes"]), "directional census changed")
        condition, example = graph_status(paths)
        scope.append(dict(family=f, state=item["state"], **{k: item[k] for k in
                          ("route_rows", "selector_cells", "event_codes", "review_files")},
                          raw_direction=condition, cycle_witness=example, multiple=sum(len(p) > 1 for p in paths),
                          reentry=sum(len(set(p)) < len(p) for p in paths), kind=next(iter(kinds), ""),
                          distinct_paths=len(set(map(tuple, paths)))))
    return native, grids, scope, tables, book


def paired_return(paths, selectors):
    """21 disjoint conflicts: any one-copy linear order breaks at least one row per pair."""
    check(len(paths) == len(selectors) == 42, "pair count")
    for i, a in enumerate(paths[:21]):
        b = paths[i+21]
        check(len(a) >= 3 and a[0] == LOOP and b[0] == "ac0915_017" and b[-1] == LOOP
              and a[1:] == b[1:-1] and LOOP not in a[1:] and selectors[i][0] == 0
              and selectors[i+21][-1] == 8 and 8 not in selectors[i], "unproven return")
    return paths[:21]+[p[:-1] for p in paths[21:]]


def plan(prior, paths):
    """Treat the picture-dependent button and its predecessor as a single sortable block."""
    check(len(set(prior)) == len(prior) and set(prior) == {e for p in paths for e in p}, "not a permutation")
    followers = {}
    for unit in prior:
        if "@" in unit:
            name, prev = unit.split("@")
            check(name == "ac4901_091" and prev in prior and prev not in followers, "underlay drift")
            followers[prev] = unit
    for path in paths:
        for i, key in enumerate(path):
            if "@" in key:
                check(i and followers.get(path[i-1]) == key, "wrong predecessor")
    plain = [e for e in prior if "@" not in e]
    order = branch.order_by_route(plain, [[e for e in p if "@" not in e] for p in paths])
    result = [u for e in order for u in ([e, followers[e]] if e in followers else [e])]
    rank = {e: j for j, e in enumerate(result)}
    check(all(all(rank[a] < rank[b] for a, b in zip(p, p[1:])) for p in paths), "not ordered")
    return result


def map_routes(doc, rows, prior):
    rules = geo.keyed(doc["routes"], "route_index")
    alias = {x["event"]: x["canonical_event"] for x in doc["canonicalization"]}
    check(set(rules) == {x["row"] for x in rows} and len(alias) == len(doc["canonicalization"])
          and set(alias) == {e for row in rows for e in row["events"]}
          and set(alias.values()) == set(doc["canonical_signature_payloads"])
          and all(alias[x] == x for x in alias.values()), "incomplete canonicalization")
    check([x.get("unit_id", x["event"]) for x in doc["editorial_timeline"]] == prior, "changed edit order")
    paths = []
    for row in rows:
        item = rules[row["row"]]
        seq = item.get("canonical_route_state_sequence", item.get("canonical_presentation_sequence"))
        check(row["kind"] == item["dirinfo_kind"] and row["selectors"] == item["selector_raw_sequence"]
              and row["events"] == item["event_sequence"] and [alias[e] for e in row["events"]]
              == [u.split("@")[0] for u in seq], "wrong route or alias")
        paths.append(seq)
    return paths


def countdown(src, rows, frames):
    """Three selector-4 continuations repeat the corresponding visible result; not six chapters."""
    cells = {(c["row"], c["selector"]): c for c in src["cells"]}
    check(len(cells) == len(src["cells"]) == 6 and len(rows) == len(src["edits"]) == 3, "countdown coverage")
    end = 120
    for row, edit in zip(rows, src["edits"], strict=True):
        i = row["row"]
        a, b = cells[i, 0], cells[i, 4]
        check(row["selectors"] == [0, 4] and row["events"] == [a["event"], b["event"]]
              and b["visual_alias_of"] == a["event"] and len(b["keys"]) == 1 and
              a["keys"][-1]["host"] == edit["host"] == b["keys"][0]["host"]
              and edit["interval"][0] == end and edit["interval"][1]-end == b["frames"]+edit["lp_tail"],
              "lost result or false alias")
        end = edit["interval"][1]
    check(end == frames, "countdown frame count")


def deferrals(group, doc, pins):
    if group not in (1, 7, 8):
        return {}
    src = ass.ref(pins, doc["source_evidence"])
    if group == 7:
        check(src["gameplay_015_status"] == "SEPARATE_BLOCKED_GAMEPLAY_COMPOSITION"
              and src["gameplay_015_story_leak_count"] == 0, "gameplay disposition")
        return {"ac7206_015": "BLOCKED_GAMEPLAY"}
    key = "deferred_native512_events" if group == 1 else "deferred_512_component_events"
    return dict.fromkeys(src[key], "DEFERRED_512")


def release_map(n, primary, index, rows, pins, refs):
    p = primary[n-1]
    family = p["family"]
    doc = geo.pinned(pins, Path(p["evidence_path"]), p["evidence_sha256"])
    if not any(len(x["events"]) > 1 for x in rows):
        return [], [], [], {}, "NO_WITHIN_ROW_ORDER"
    media = [(x["edition"], x["sha256"], int(x["frame_count"])) for x in index if x["family"] == family]
    check(doc["family"] == family and sorted(media) == sorted(
        (x["edition"], x["sha256"], int(x["frame_count"])) for x in doc["media"]), "edition drift")
    if doc["schema"] == "native416_v334":
        doc = ass.ref(pins, doc["source_evidence"])
    frames = int(p["frame_count"])
    if n == 35:
        countdown(doc["evidence"], rows, frames)
        return [], [], [], {}, "VISUAL_ALIAS"
    chapters = doc.get("chapters") or doc.get("edit") or doc["mix"]["chapters"]
    branch.clock.grid(chapters, frames)
    order = [x["cut"] if n == 4 else x.get("unit_id", x["event"]) for x in chapters]
    skip = deferrals(n, doc, pins)
    bindings = {k: k for k in order}
    if n == 4:
        bindings = {e: c["cut"] for c in chapters for e in c["source_events"]}
        check(len(bindings) == sum(len(c["source_events"]) for c in chapters) == 17, "ending alias")
    if 25 <= n <= 28:
        if n == 28:
            folder = Path(doc["source_evidence"]["path"]).parent/"manifests"
        else:
            folder = ass.evidence(primary, index, n, pins)[4]["ja"].parent
        path = folder/"PRODUCTION_MANIFEST.json"
        manifest = geo.pinned(pins, path, refs[str(path)])
        authority = ass.ref(pins, manifest["inputs"]["route_authority"])
        paths = map_routes(authority, rows, order)
    else:
        check(set(bindings).isdisjoint(skip) and set(bindings) | set(skip) ==
              {e for row in rows for e in row["events"]}, "unclassified event")
        paths = [[bindings[e] for e in x["events"] if e not in skip] for x in rows]
    sortable = paths
    if n == 25:
        paired_return([x["events"] for x in rows], [x["selectors"] for x in rows])
        sortable = paired_return(paths, [x["selectors"] for x in rows])
    proposed = plan(order, [path for path in sortable if path])
    return chapters, paths, proposed, skip, "CHAPTERS"


def compare(n, family, rows, chapters, paths, proposed, skip, mode):
    prior = [x["cut"] if n == 4 else x.get("unit_id", x["event"]) for x in chapters]
    before = {e: i+1 for i, e in enumerate(prior)}
    after = {e: i+1 for i, e in enumerate(proposed)}
    report, blocks = [], []
    cursor = 0
    for e in proposed:
        part = chapters[before[e]-1]
        start, end = part["start_frame"], part["end_frame_exclusive"]
        blocks.append(dict(group=n, family=family, unit=e, old_position=before[e], old_start=start, old_end=end,
                           proposed_position=after[e], proposed_start=cursor, proposed_end=cursor+end-start,
                           frames=end-start, moved=before[e] != after[e], approved=False))
        cursor += end-start
    for i, row in enumerate(rows):
        names = row["events"]
        path = paths[i] if paths else []
        missing = [e for e in names if e in skip]
        prior_positions = [before[e] for e in path]
        new_positions = [after[e] for e in path]
        check(len(path) == len(set(path)) and (not paths or len(path)+len(missing) == len(names)), "lost stage")
        backward = prior_positions != sorted(prior_positions)
        circular = n == 25 and path[-1] == LOOP
        check((new_positions != sorted(new_positions)) == circular, "proposed order mismatch")
        if circular:
            check(backward and new_positions[-1] == 1 and new_positions[:-1] == sorted(new_positions[:-1]),
                  "not a single return to first chapter")
        if mode == "VISUAL_ALIAS":
            result = mode
        elif len(names) == 1:
            result = "SINGLE"
        elif missing:
            check(not backward, "review retained subsequence")
            result = "PARTIAL" if path else "FULLY_DEFERRED"
        elif circular:
            result = "RETURN_TO_HEAD"
        else:
            result = "REORDER" if backward else "ORDERED"
        report.append(dict(group=n, family=family, kind=row["kind"], row=row["row"], result=result,
                           selectors=row["selectors"], events=">".join(names), bound_units=">".join(path),
                           deferred="|".join(e+":"+skip[e] for e in missing), old_positions=prior_positions,
                           proposed_positions=new_positions, old_descends=backward, linear_after=(
                               result in ("ORDERED", "REORDER")), wrap_to_first=circular,
                           held=n in HELD, native_session_proven=False))
    return report, blocks


def audit(root):
    pins = {}
    primary, index = ass.indexes(root, pins)
    history.link(pins, geo.parent.index.release.fix.PLAN, geo.V23)
    hub.validate_links((root/hub.HUB/"releases"/hub.RELEASE).resolve(strict=True), index, pins)
    refs, watch = geo.readback(root, pins, old.OUT, branch.bg.states.V370, ["INPUTS.json", "FIRST_WATCH.csv"])
    play = [dict(group=i, **x) for i, x in enumerate(primary, 1) if i not in HELD]
    history.link(pins, root/hub.HUB/old.NAME, WATCH)
    check(sha(hub.playlist(play)) == WATCH and [x["sha256"] for x in watch] == [x["sha256"] for x in play],
          "first watch mismatch")
    native, grids, scope, tables, book = table_scope(root, pins)
    check(len(book) == 116 and {p["family"] for p in primary} ==
          {f for f, x in book.items() if x["state"] == "HUMAN_PLAYBACK_REQUIRED"}, "inventory mismatch")
    facts, edits, groups = [], [], []
    for n, item in enumerate(primary, 1):
        f = item["family"]
        rows = tables[f]
        check(book[f]["primary_sha256"] == item["sha256"] and rows, "different source file")
        data = release_map(n, primary, index, rows, pins, refs)
        results, blocks = compare(n, f, rows, *data)
        facts.extend(results)
        edits.extend(blocks)
        groups.append(dict(group=n, family=f, held=n in HELD, mode=data[-1], rows=len(rows),
                           units=len(blocks), frames=int(item["frame_count"]),
                           old_descends=sum(x["old_descends"] for x in results),
                           moved=sum(row["moved"] for row in blocks),
                           **outcome_counts(results)))
    outcomes = Counter(x["result"] for x in facts)
    findings = {x["group"]: x["old_descends"] for x in groups if x["old_descends"]}
    check(findings == {3: 6, 23: 7, 25: 21, 26: 34, 27: 65} and set(findings) <= HELD
          and len(facts) == 880 and sum(len(y["events"]) for x in primary for y in tables[x["family"]]) == 2624
          and outcomes["SINGLE"] == 190 and outcomes["RETURN_TO_HEAD"] == 21 and outcomes["REORDER"] == 112,
          "unexpected route-order result")
    summary = dict(status="ORDER_AUDIT_ONLY", kinds=len(grids), all_rows=sum(x["rows"] for x in grids),
                   slots=sum(x["slots"] for x in grids), nonempty=sum(x["nonempty"] for x in grids),
                   native_checks=len(native), native416_families=len(book),
                   census_rows=sum(int(x["route_rows"]) for x in scope),
                   census_events=sum(int(x["event_codes"]) for x in scope),
                   census_cells=sum(int(x["selector_cells"]) for x in scope),
                   raw_graph=dict(Counter(x["raw_direction"] for x in scope)),
                   v23_groups=len(groups), v23_files=len(index), matched_rows=len(facts),
                   stage_order=dict(outcomes), old_descending_rows=findings, playlist_sha256=WATCH,
                   review=len(play), held=sorted(HELD), first_watch_descending_rows=0,
                   note="Selector precedence only, not observed playback. No coverage claim for skipped stages.",
                   media_changed=False, human_approved=False, publishable=False)
    return policy.outputs(summary, pins, GRID=grids, SCOPE=scope, GROUPS=groups, ROUTES=facts, EDIT_PLAN=edits)


def outcome_counts(results):
    counts = Counter(row["result"] for row in results)
    return {k.lower(): counts[k] for k in ("ORDERED", "REORDER", "RETURN_TO_HEAD", "PARTIAL", "FULLY_DEFERRED",
                                          "SINGLE", "VISUAL_ALIAS")}


def run(root, mode):
    out = audit(root)
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "audit drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
