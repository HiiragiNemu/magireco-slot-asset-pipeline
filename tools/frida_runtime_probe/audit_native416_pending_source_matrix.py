"""Relate pending families, selectors, media provenance and sound clocks, not film counts."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import audit_native416_pending_collections as old
from .audit_final_media_history import check, sha

geo, fam = old.geo, old.fam
OUT = "native416_pending_source_matrix_v493_20261216"
V492 = "74E3CD099E646DE5B133680C2E439FBE7AC4619AEEA665D1E3E0FF26C130EEE8"
SCENE = "native416_scene_clocks_v320_20261213"
V320 = "98471737118648D1548099B7599E5C4BCD93FDD22DA79BD40E497B705D8CC436"
SOUND = "native416_pending_sound_clocks_v445_20261215"
V445 = "B0562C20429E07EBEE1E5232A5F167D3747352621FB0214CE201939D9F03E1BE"
CMD = "native416_event_commands_v454_20261216"
V454 = "5156303F0E376DAC6004535C5156B150E7D412CFB1EFC68481D910CF4EC27286"


def group(data, field, scope):
    result = defaultdict(list)
    for z in data:
        if z["family"] in scope:
            result[z[field]].append(z)
    return result


def selection(slots, row):
    for item in row["routes"].split("|"):
        route, col = map(int, item.split(":"))
        check(route >= 0 and 0 <= col <= 8 and col not in slots[route], "duplicate or invalid selector")
        slots[route][col] = row["event"]


def native(site, sources):
    if (site["width"], site["height"]) != ("416", "232"):
        return False
    src = sources[site["identity"]]
    check((site["source"], site["source_frames"]) == (src["name"], src["frames"]), "layer source drift")
    return True


def event_record(row, meta, cuts, nodes, layers, sounds, ops, db, clips):
    event = row["event"]
    main, = [z for z in cuts if z["role"] == "primary"]
    for field in ("event", "family", "routes", "primary_index", "secondary"):
        check(row[field] == meta[field], "stale event join")
    check(all(z["event"] == event and z["family"] == row["family"]
              for z in cuts+nodes+layers+sounds+ops) and meta["render_allowed"] == "False", "event mismatch")
    play = Counter((z["ref20"], z["bus"], z["sound_id"], int(z["delay_ms"])*48) for z in ops
                   if z["operation"] == "PLAY")
    check(play == Counter((z["request"], z["bus"], z["sound_id"], int(z["start_sample"])) for z in sounds
                          if z["origin"] == "event"), "root request drift")
    check(sum(int(z["calls"]) for z in nodes) == sum(z["origin"] != "event" for z in sounds)
          and sum(int(z["layers"]) for z in nodes) == len(layers), "node counts")
    visible = [z for z in layers if native(z, db)]
    ids = sorted({z["identity"] for z in visible})
    audio = [z for z in sounds if z["bus"] != "BGM"]
    check(len(audio) == int(meta["total_non_bgm"]) and all(z["bus"] in ("VOICE", "SE") for z in audio),
          "unexpected sound role")
    flags = []
    missing = sum(z["status"] == "NO_TABLE_NAME" for z in layers)
    hold = sum(z["status"] == "HOLD_SPAN_MISMATCH" for z in layers)
    outside = sum(z["timing"] == "REVIEW_STOP_OR_CARRY" for z in audio)
    unknown = sum(z["timing"] == "MISSING_PARENT" for z in audio)
    check(unknown == int(meta["missing"]), "missing clock count")
    for test, flag in ((not ids, "NO_DIRECT_416"), (missing, "MISSING_LAYER"), (hold, "SPAN_MISMATCH"),
                       (unknown, "MISSING_PARENT"), (outside, "TAIL_POLICY"), (meta["blocked_duration"] == "True",
                       "RECHECK_DURATION"), (meta["overlay"] == "True", "OVERLAY"), (row["control"], "CONTROL"),
                       (row["secondary"], "SECONDARY"), (any(z["operation"].startswith("STOP") for z in ops),
                       "STOP"), (any(z["operation"].startswith("OP4") for z in ops), "UNRESOLVED_OP4")):
        if test:
            flags.append(flag)
    return dict(family=row["family"], event=event, primary_frames=int(main["cut_frames"]),
                secondary=row["secondary"], selectors=row["routes"], control=row["control"],
                sources="|".join(ids), in_silent_catalog="|".join(k for k in ids if k in clips),
                own_sources=sum(db[k]["owner"] == row["family"] for k in ids),
                references=len(visible), other_size=len(layers)-len(visible)-missing, no_table=missing,
                mismatch=hold, hosts=len(nodes), voice=sum(x["bus"] == "VOICE" for x in audio),
                se=sum(x["bus"] == "SE" for x in audio), bgm_excluded=len(sounds)-len(audio),
                missing=unknown, outside=outside, issues="|".join(flags) or "CHECK_COMPOSITION_AND_UNIQUENESS",
                render_allowed=False)


def variant(row, refs, clip, owners):
    edge = sorted({z["event"] for z in refs})
    return dict(owner=row["owner"], identity=row["identity"], name=row["name"], source_frames=int(row["frames"]),
                owner_in_scope=row["owner"] in owners, visual_sha256=row["visual_sha256"],
                mp4_sha256=row["mp4_sha256"], provenance=row["disposition"], refs=len(refs),
                event_count=len(edge), events="|".join(edge),
                borrowed_by="|".join(sorted({z["family"] for z in refs if z["family"] != row["owner"]})),
                historical_collection=clip["collection"] if clip else "",
                status="CHECK_LAYER_CONTEXT" if refs else "NO_416_SITE_IN_PENDING_SET",
                full_event_covered=False)


def build(root):
    pins = {}
    pending, = geo.readback(root, pins, old.draft.hub.OUT, old.draft.V483, ["PENDING_SCOPE.csv"])
    clips, = geo.readback(root, pins, old.OUT, V492, ["CLIPS.csv"])
    sources, = geo.readback(root, pins, old.BIND, old.V308, ["ALL_SOURCES.csv"])
    records, cuts, hosts, layers, extras = geo.readback(root, pins, SCENE, V320,
        ["EVENTS.csv", "CUTS.csv", "HOSTS.csv", "LAYERS.csv", "OTHER_CUTS.csv"])
    meta, sounds = geo.readback(root, pins, SOUND, V445, ["EVENTS.csv", "AUDIO_SITES.csv"])
    ops, = geo.readback(root, pins, CMD, V454, ["COMMANDS.csv"])
    scope = geo.keyed(pending, "family")
    catalog, db = geo.keyed(clips, "identity"), geo.keyed(sources, "identity")
    by_family, other = (group(z, "family", scope) for z in (records, extras))
    grouped = [group(z, "event", scope) for z in (cuts, hosts, layers, sounds, ops)]
    summary = geo.keyed([z for z in meta if z["family"] in scope], "event")
    families, events, selectors, refs = [], [], [], defaultdict(list)
    for key, base in scope.items():
        local, routes, needed = [], defaultdict(dict), set()
        owned = {s for s, z in db.items() if z["owner"] == key}
        for z in by_family[key]:
            event = z["event"]
            check(z["family_state"] == base["state"], "state drift")
            selection(routes, z)
            parts = [items.pop(event, []) for items in grouped]
            item = event_record(z, summary.pop(event), *parts, db, catalog)
            local.append(item)
            for x in parts[2]:
                if native(x, db):
                    refs[x["identity"]].append(x)
                    needed.add(x["identity"])
        check(sorted(routes) == list(range(int(base["route_rows"]))) and len(local) == int(base["events"])
              and len(owned) == int(base["native_source_entries"]), "family denominator")
        by_id = geo.keyed(local, "event")
        for r, cols in sorted(routes.items()):
            # Columns are selector positions, not an instruction to concatenate or play all members.
            members = [by_id[cols[c]] for c in sorted(cols)]
            refs_here = {s for e in members for s in e["sources"].split("|") if s}
            selectors.append(dict(family=key, row=r, cells=len(cols),
                assignments="|".join(str(c)+":"+cols[c] for c in sorted(cols)),
                distinct_events=len(set(cols.values())), sources=len(refs_here),
                old_catalog_refs=len(refs_here & catalog.keys()), timeline_known=False, render_allowed=False))
        events.extend(local)
        counts = {k: sum(z[k] for z in local) for k in ("references", "other_size", "no_table", "mismatch",
                   "voice", "se", "bgm_excluded", "missing", "outside")}
        families.append(dict(family=key, state=base["state"], events=len(local), rows=len(routes),
            assignments=sum(len(x) for x in routes.values()), other_cuts=sum(x["status"] == "NO_TYPE2_LINK"
            for x in other[key]), owned=len(owned), owned_in_this_family=len(owned & needed),
            imported=len(needed-owned), owned_not_local=len(owned-needed), layers_needed=len(needed),
            old_catalog_sources=len(needed & catalog.keys()), old_catalog_not_present=len(needed-catalog.keys()),
            distinct_layer_signatures=len({db[s]["visual_sha256"] for s in needed}),
            **counts, render_allowed=False, new_group_count="UNDETERMINED"))
    check(not summary and not any(grouped) and set(catalog) <= set(refs), "unreconciled event or material")
    owned = {s for s, z in db.items() if z["owner"] in scope}
    union = owned | set(refs)
    index = [variant(db[s], refs.get(s, []), catalog.get(s), scope) for s in sorted(union)]
    totals = {k: sum(z[k] for z in families) for k in ("events", "rows", "assignments", "other_cuts",
              "references", "other_size", "no_table", "mismatch", "voice", "se", "bgm_excluded", "missing", "outside")}
    check(len(scope) == 68 and len(events) == totals["events"] == 2966 and len(selectors) == totals["rows"] == 3940
          and totals["assignments"] == 10825 and len(owned) == 1782 and len(refs) == 1697 and len(index) == 1794
          and totals["references"] == sum(z["refs"] for z in index) == 5743 and totals["missing"] == 3,
          "pending source totals")
    result = dict(families=len(scope), states=dict(Counter(z["state"] for z in pending)),
                  owned=len(owned), owner_without_site=len(owned-set(refs)), other_owners=len(set(refs)-owned),
                  referenced=len(refs), referenced_visual_hashes=len({db[s]["visual_sha256"] for s in refs}),
                  material_only=len(catalog), remaining_not_in_these_collections=len(set(refs)-catalog.keys()),
                  missing_parent=[z["event"] for z in events if z["missing"]],
                  render_allowed=False, human_approved=False, upload=False, **totals,
                  scope="Pending set only. No timing inferred from selector columns. A silent catalogue match "
                        "does not prove a composite, route, voice or subtitle. Counts are not film counts.")
    return fam.stages.policy.outputs(result, pins, FAMILIES=families, EVENTS=events, SELECTORS=selectors, SOURCES=index)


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
