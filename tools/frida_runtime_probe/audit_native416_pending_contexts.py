"""Reconcile pending selector grids without confusing a shared cue with a shared branch."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import audit_native416_pending_equivalence as prior
from .audit_final_media_history import check, sha

geo, fam, matrix = prior.geo, prior.fam, prior.matrix
stages = fam.stages
OUT = "native416_pending_contexts_v497_20261216"
V496 = "EDE58035D2901F867EE1CDF798E13DE720A20E7E3039598A46E6F94D28790DB4"


def row_key(cells, records, field="signature", *, positional=True):
    # Holes matter. A fallback from selector 2 can differ even if the nonempty list is identical.
    check(cells and all(type(c) is int and 0 <= c < 9 and e in records for c, e in cells)
          and sorted(set(c for c, _ in cells)) == [c for c, _ in cells], "bad cell order")
    return prior.digest([(c if positional else None, records[e][field]) for c, e in cells])


def read_grids(root, pins):
    families, raw, selectors = geo.readback(root, pins, matrix.OUT, prior.overlap.tail.V493,
                                           ["FAMILIES.csv", "EVENTS.csv", "SELECTORS.csv"])
    scenes, = geo.readback(root, pins, matrix.SCENE, matrix.V320, ["EVENTS.csv"])
    records, clusters = geo.readback(root, pins, prior.OUT, V496, ["EVENTS.csv", "CLUSTERS.csv"])
    records = geo.keyed(records, "event")
    scope = geo.keyed(families, "family")
    scene = geo.keyed([z for z in scenes if z["family"] in scope], "event")
    check(scene.keys() == records.keys() == geo.keyed(raw, "event").keys(), "different event set")
    kinds = {}
    for event, z in scene.items():
        check(records[event]["selectors"] == z["routes"] and records[event]["merge_allowed"] == "False"
              and kinds.setdefault(z["family"], int(z["kind"])) == int(z["kind"]), "selector owner")
    check(set(scope)-kinds.keys() == {"ac7111"} and not int(scope["ac7111"]["rows"])
          and len(set(kinds.values())) == len(kinds), "unbound dispatcher")
    refs = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]
    binary = Path(refs["binary"]["path"])
    check(refs["binary"]["sha256"] == geo.duo.abi.GAME, "route binary")
    pins[str(binary)] = geo.duo.abi.GAME
    routes = geo.pinned(pins, Path(refs["routes"]["path"]), refs["routes"]["sha256"])
    source = defaultdict(list)
    for z in routes:
        source[int(z["kind"])].append(z)
    grids = stages.policy.grids(binary, {k: source[k] for k in kinds.values()})
    table = {}
    for f, k in kinds.items():
        check(len(grids[k]) == int(scope[f]["rows"]) and len(source[k]) == int(scope[f]["assignments"]),
              "grid shape")
        names = {}
        for z in source[k]:
            e = z["scene_name"]
            code = int(z["code_hex"], 16)
            check(z["base_name"] == scene[e]["family"] == f and 0 < code < 2**63 and
                  scene[e]["info"] == z["event_info_index"] and scene[e]["code"] == z["code_hex"]
                  and names.setdefault(code, e) == e, "selector code join")
        for idx, codes in enumerate(grids[k]):
            check(len(codes) == 9 and any(codes), "unsupported selector shape")
            table[f, idx] = [(c, names[code]) for c, code in enumerate(codes) if code]
    result = []
    for z in selectors:
        key = z["family"], int(z["row"])
        cells = table.pop(key)
        check(z["assignments"] == "|".join(f"{c}:{e}" for c, e in cells)
              and len(cells) == int(z["cells"]) and z["timeline_known"] == z["render_allowed"] == "False",
              "native selection drift")
        result.append((z, kinds[z["family"]], cells))
    check(not table, "unindexed selector rows")
    return result, records, clusters


def make_rows(g, records):
    result, groups = [], {field: defaultdict(list) for field in ("projection", "ordered", "compact")}
    for z, kind, cells in g:
        f, row = z["family"], int(z["row"])
        hist = Counter(e for _, e in cells)
        repeated = [e for e, n in hist.items() if n > 1]
        check(len(repeated) <= 1 and len(hist) == int(z["distinct_events"]) and
              len({records[e]["signature"] for e in hist}) == len(hist), "new cross-position alias")
        cols = [c for c, e in cells if e in repeated]
        item = dict(family=f, kind=kind, row=row, assignments=z["assignments"], cells=len(cells),
            projection=row_key(cells, records, "projection"), ordered=row_key(cells, records),
            compact=row_key(cells, records, positional=False), repeated_event="|".join(repeated),
            repeated_columns="|".join(map(str, cols)), contains_voice=any(int(records[e]["voice"]) for e in hist),
            merge_allowed=False)
        for field in groups:
            groups[field][f, item[field]].append(item)
        result.append(item)
    return result, groups


def contrasts(groups, field):
    for (f, digest), items in groups[field].items():
        n = len({z["ordered"] for z in items})
        if len(items) > 1 and (field == "ordered" or n > 1):
            yield dict(family=f, test=field, compared=digest, rows="|".join(str(z["row"]) for z in items),
                       members=len(items), positional_variants=n, voice=any(z["contains_voice"] for z in items),
                       merge_allowed=False)


def voiced(rows, groups, clusters, bindings):
    selected, members = {}, set()
    for item in clusters:
        if item["has_voice"] == "True":
            check(item["merge_allowed"] == "False", "unexpected merge")
            for event in item["events"].split("|"):
                check(event not in members, "two clusters")
                members.add(event)
                voice, = [s for s in bindings[event] if s["bus"] == "VOICE"]
                check(voice["blocked"] == "False" and voice["nominal"] == voice["projected"] and
                      voice["source_sha256"] and voice["projected"], "ambiguous voice")
                selected[event] = voice
    results, cues, context = [], [], set()
    for z in rows:
        cells = [x.split(":") for x in z["assignments"].split("|")]
        hits = [(c, e) for c, e in cells if e in members]
        if not hits:
            continue
        col, event = hits[0]
        check(len(hits) == 1 and len(groups["ordered"][z["family"], z["ordered"]]) == 1,
              "check shared voiced contexts")
        line = selected[event]
        context.update(e for c, e in cells)
        results.append(dict(family=z["family"], row=z["row"], column=col, event=event,
            request=line["request"], slot=line["slot"], start=line["projected"], samples=line["length"],
            source_sha256=line["source_sha256"], row_signature=z["ordered"],
            companions="|".join(f"{c}:{e}" for c, e in cells if c != col), merge_allowed=False))
    for e in sorted(context):
        for s in bindings[e]:
            if s["bus"] == "BGM":
                check(s["blocked"] == "True", "BGM gate")
            cues.append(dict(**s, shared_event=e in members, render_allowed=False))
    check(members == {z["event"] for z in results}, "unplaced voice")
    return results, cues, context


def build(root):
    pins = {}
    native, records, clusters = read_grids(root, pins)
    rows, groups = make_rows(native, records)
    tested = [z for field in groups for z in contrasts(groups, field)]
    repeats = [z for z in rows if z["repeated_event"]]
    bindings, = geo.readback(root, pins, prior.overlap.SLOTS, prior.overlap.V459, ["BINDINGS.csv"])
    voices, cues, nearby = voiced(rows, groups, clusters, stages.sel.grouped(bindings))
    summary = dict(grids=len({z["kind"] for z in rows}), without_grid=["ac7111"], events=len(records),
        rows=len(rows), occupied=sum(z["cells"] for z in rows), signature_counts={k: len(v) for k,v in groups.items()},
        test_sets=dict(Counter(z["test"] for z in tested)), repeated_columns=dict(Counter(z["repeated_columns"]
        for z in repeats)), voiced_sets=sum(z["has_voice"] == "True" for z in clusters),
        voiced_members=len({z["event"] for z in voices}), voiced_rows=len(voices), nearby_events=len(nearby),
        voiced_requests=dict(Counter(z["request"] for z in voices)),
        nearby_cue_sites=dict(Counter(z["bus"] for z in cues)), render_allowed=False, human_approved=False,
        merge_allowed=False, upload=False,
        scope="Selection evidence only. A row is neither a sequence of plays nor a final movie.")
    check(summary["signature_counts"] == {"projection": 3841, "ordered": 3845, "compact": 3748}
          and summary["repeated_columns"] == {"6|7": 76, "5|8": 15, "2|7": 6}
          and len(rows) == 3940 and summary["occupied"] == 10825 and len(repeats) == 97
          and (len(voices), len(nearby), summary["voiced_members"], summary["voiced_sets"]) == (121, 51, 16, 5)
          and summary["nearby_cue_sites"] == {"BGM": 3, "VOICE": 34, "SE": 69}
          and not any(z["voice"] for z in tested if z["test"] == "ordered"), "context totals")
    return fam.stages.policy.outputs(summary, pins, ROWS=rows, CONTRASTS=tested, REPEATED=repeats,
                                     VOICED=voices, CUES=cues)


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
