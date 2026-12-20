"""Close counter neighbours by selector cell, independent of actual activation."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

from . import audit_ac0912_counter_roots as base
from .audit_final_media_history import check, sha

geo, fam, stages, link, scope = base.geo, base.fam, base.stages, base.link, base.scope
reg = base.delivery.reg
OUT = "native416_counter_neighbours_v536_20261216"
V535 = "B7B9FE1BFCFFDE3BCD7C6FF3325BE1729A95B38154CB7A37506A778B6E2ECD1F"
SHARED = "BE75889F94DE5FBBBCEDBA72E65E047FA946219711B5DC674AC900DD68D0C1E5"


def by_route(routes, events, names):
    # Confirm the complete row, not just the counter positions or immediately adjacent names.
    take = {(x["base_name"], int(x["row_index"])) for x in routes if x["scene_name"] in names}
    rows, seen = defaultdict(dict), set()
    for x in routes:
        key = x["base_name"], int(x["row_index"])
        if key not in take:
            continue
        col = int(x["selector_raw"])
        parent = events[x["scene_name"]]
        check(0 <= col <= 8 and col not in rows[key] and x["route_status"] == "ok" and
              (parent["family"], parent["key"], parent["info"], parent["kind"]) ==
              (key[0], x["code_ascii_le"], x["event_info_index"], x["kind"]) and
              int(parent["code"], 0) == int(x["code_hex"], 0), "ambiguous cell")
        rows[key][col] = parent["event"]
        seen.add((parent["event"], key[1], col))
    check(seen == {(e, i, c) for e, item in events.items() for visit in item["routes"].split("|")
                   for i, c in [tuple(map(int, visit.split(":")))] if (item["family"], i) in take},
          "different selector set")
    return rows


def read_tables(root, pins):
    data = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]["routes"]
    routes = geo.pinned(pins, Path(data["path"]), data["sha256"])
    source, cuts = geo.readback(root, pins, scope.sc.OUT, link.V320, ["EVENTS.csv", "CUTS.csv"])
    events = geo.keyed(source, "event")
    layers, = geo.readback(root, pins, base.OUT, V535, ["ROOTS.csv"])
    tracked = {z["event"]: int(z["layer"]) for z in layers if z["event"] in events and z["state"] == "COUNTER"}
    table = by_route(routes, events, tracked)
    required = {name for row in table.values() for name in row.values()}
    selected = [z for z in cuts if z["event"] in required]
    check(len(tracked) == 28 and len(table) == 937 and sum(map(len, table.values())) == 4394
          and len(required) == 541 and len(selected) == 640, "incomplete population")
    return events, tracked, table, selected


def options(cut, digest, overlays):
    # Separate contracts from v535. These are structural checks only; logical slots are not media.
    if cut == "ac0904_116":
        check(digest == SHARED, "unknown repeated resource")
        return {"duplicate_count": 1}
    if cut == "ac4911_003":
        return {"unkeyed": {(cut, "cap4911_ketui_iro_001.z2d")}}
    if cut.startswith("ac0916_"):
        table = {f"cap0916_{who}_oshite_001": i for i, who in
                 enumerate(("iro", "yac", "tur", "sana", "fer", "kur", "hom", "mad"), 182)}
        table.update(ac0916_chance_btn=190, ac0916_chance_btn_deka=191, ac0916_chance_btn_mokyu=192)
        if overlays and cut != "ac0916_007":
            fields = overlays.split(";")
            check(all(k.endswith(":0") and k[:-2] in table for k in fields), "unknown logical slot")
            return {"selectors": {k[:-2]: table[k[:-2]] for k in fields}}
        return {"tags": ("@SMH",)}
    if cut in ("ac7201_001", "ac7201_002"):
        check(overlays == "ac7201_1on_2on_set:0", "changed external selector")
        return {"selectors": {"ac1102_1on_2on_set": 144}}
    return {}


def cut_trees(root, pins, events, selected):
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", scope.sc.DIRECT)
    with ZipFile(direct["apk"]) as apk:
        gb = apk.read("assets/gdb.bin")
    check(sha(gb) == direct["members"]["gdb"], "GDB drift")
    trees, audit, issues = defaultdict(dict), [], []
    for z in selected:
        event, cut, scene = z["event"], z["cut"], z["scene"]
        meta = events[event]
        check(z["role"] in ("primary", "secondary") and
              scene == (event if z["role"] == "primary" else meta["secondary"]), "unbound scene")
        i = int(meta["primary_index"])
        if z["role"] == "secondary":
            i = 1-i
        start = int(z["address"], 16)
        raw = gb[start:start+8+int.from_bytes(gb[start+4:start+8], "little")]
        check(sha(raw) == z["sha256"] and i in (0, 1) and i not in trees[event], "different scene order")
        policy = options(cut, z["sha256"], meta["overlays"])
        tree = base.scene(raw, cut, int(z["cut_frames"]), slots, additional=policy)
        trees[event][i] = tree
        label = dict(family=z["family"], event=event, scene_index=i, scene=scene, cut=cut)
        info = [(k, v) for k, item in tree.items() for v in item["leaves"]]
        if not tree:
            check(z["role"] == "primary" and meta["secondary"] and len(raw) >= 100,
                  "unbound zero-layer tree")
        repeated = {slot for slot, n in Counter(v["slot"] for k, v in info if v["keys"]).items() if n > 1}
        if repeated:
            check(cut == "ac0904_116" and repeated == {75} and
                  [v["name"] for _, v in info if v["slot"] == 75] ==
                  ["ac0904_iroha_s_c02.z2d", "ac0904_iroha_m_c03.z2d"], "unknown alias")
        for k, v in info:
            state = ("NO_MOTION_KEY" if not v["keys"] else "REPEATED_SLOT" if v["slot"] in repeated else
                     "OTHER_SELECTOR" if v["name"] in policy.get("selectors", {}) else "")
            if state:
                issues.append(dict(**label, layer=k, state=state, name=v["name"], slot=v["slot"],
                                   source_or_time_inferred=False))
        audit.append(dict(**label, primary=z["role"] == "primary", offset=z["cut_offset"], frames=z["cut_frames"],
                          sha256=z["sha256"], layer_count=len(tree), leaves=len(info),
                          touched="|".join(map(str, tree)), states="|".join(base.classify(x) for x in tree.values()),
                          callbacks="|".join(f'{k}:{v["callback"]}:{v["callback_frame"]}' for k, v in tree.items()
                                             if v["callback"])))
    check(all(set(t) == set(range(1+bool(events[e]["secondary"]))) for e, t in trees.items()),
          "missing secondary or primary")
    return trees, audit, issues


def replacement(sites, active, target):
    """Report the next structural definition, not an actual stop or an elapsed time."""
    choices = [(j, e, i, base.classify(t[target])) for j, e, i, t in sites if j > active and target in t]
    if not choices:
        return dict(next_col="", next_event="", next_scene="", relation="NO_LATER_DEFINITION", later_count=0)
    j, event, i, state = choices[0]
    return dict(next_col=j, next_event=event, next_scene=i, relation=state, later_count=len(choices))


def timeline(row, trees):
    return [(j, row[j], i, t) for j in sorted(row) for i, t in sorted(trees[row[j]].items())]


def build(root):
    pins = {}
    events, tracked, table, selected = read_tables(root, pins)
    trees, audit, issues = cut_trees(root, pins, events, selected)
    check(Counter(x["state"] for x in issues) == {"NO_MOTION_KEY": 2, "REPEATED_SLOT": 2, "OTHER_SELECTOR": 42}
          and sum(z["leaves"] for z in audit) == 1331 and sum(z["layer_count"] for z in audit) == 1256 and
          sum(not z["layer_count"] for z in audit) == 19 and sum(bool(z["callbacks"]) for z in audit) == 8,
          "unexpected neighbour shape")
    effect, rows = [], []
    for (family, n), row in sorted(table.items()):
        sites = timeline(row, trees)
        for col, event in sorted(row.items()):
            rows.append(dict(family=family, row=n, col=col, event=event, key=events[event]["key"],
                             kind=events[event]["kind"], control=events[event]["control"],
                             counter=event in tracked))
            if event not in tracked:
                continue
            target = tracked[event]
            seen = [(i, base.classify(t[target])) for j, _, i, t in sites if j == col and target in t]
            check(seen and seen[-1][1] == "COUNTER" and sum(z[1] == "COUNTER" for z in seen) == 1,
                  "same-event counter displaced")
            later = replacement(sites, col, target)
            effect.append(dict(family=family, row=n, col=col, event=event, layer=target, scene_index=seen[-1][0],
                               same_event_previous=seen[0][1] if len(seen) > 1 else "",
                               **later, endpoint_observed=False))
    count = Counter(z["relation"] for z in effect)
    check(len(effect) == 1013 and count == {"NO_LATER_DEFINITION": 872, "OTHER_ROOT": 65, "COUNTER": 76}
          and sum(x["later_count"] for x in effect) == 156 and
          all((z["relation"] == "COUNTER") == (z["event"] == z["next_event"]) for z in effect),
          "unexpected later definition")
    summary = dict(events=len(trees), scenes=len(audit), cells=len(rows), rows=len(table), occurrences=len(effect),
                   potential_next=dict(count), zero_layer_scenes=19, exceptions=len(issues),
                   scope="All v320 rows with these counter slots. Ordered definitions only, not a session. "
                         "A zero-root cut does not clear a layer; an explicit empty root can replace it. "
                         "Do not deduplicate same-event re-entry or reassign a missing key.",
                   render_allowed=False, human_approved=False, upload=False)
    return stages.policy.outputs(summary, pins, SCENES=audit, CELLS=rows, SUCCESSORS=effect, EXCEPTIONS=issues)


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
