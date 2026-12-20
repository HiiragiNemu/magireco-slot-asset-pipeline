"""Cross-check every direct SE of the current review families against the actual edit sources."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import audit_native416_parent_audio_catalog as cat
from . import audit_native416_imported_audio_origins as imports
from .audit_final_media_history import check, sha

geo, fam, clocks = cat.geo, cat.fam, cat.clocks
ledger = imports.ledger
draw = ledger.replay.draw
OUT = "native416_review_direct_sound_v592_20261216"
V591 = "64147F440D2826FAAE0AB016F6302B8B260375836893149D2A20CA288C50EF21"
V557 = "B3CA2A08FDDB26FF0DBCC8FE9081F880E7E0F5F84BCC1FA05B47AC04B8F36227"
V547 = ("native416_review_page_bindings_v547_20261216",
        "DBE882D0FC1713CA2D39E884A1A960902F8342DC70E211209821930E8D2F3353")
FIELDS = ("sound_order", "hash_le_hex", "request", "command_index", "raw_opcode", "raw_w0", "raw_w1",
          "delay_ms", "priority_w4", "raw_w5", "ref20", "ref21", "bus", "sound_id", "ogg")


def witness(group, candidates, request, digest, op_list):
    check(candidates and len(set(candidates)) == len(candidates), "empty or duplicate event list")
    matches = []
    for event in candidates:
        options = [z for z in op_list[event] if z["sha256"] == digest and z["bus"] == "SE"
                   and request in (z["parent"], z["leaf"]) and z["group"] == group]
        check(len(options) == 1, f"{event} missing or ambiguous SE {request}")
        matches.extend(options)
    check(len({tuple(z[k] for k in ("parent", "order", "command", "leaf", "delay_ms", "sound"))
               for z in matches}) == 1, "unequal route commands")
    return matches


def edit_sources(root, pins, watch, routes):
    stems, = geo.readback(root, pins, *V547, ["STEMS.csv"])
    clips, metadata, originals = geo.readback(root, pins, imports.OUT, V557,
                                             ["ENTRIES.csv", "TAILS.csv", "INPUTS.json"])
    bank, = geo.readback(root, pins, draw.draw.base.OUT, draw.draw.old.V420, ["SOUND.csv"])
    more, = geo.readback(root, pins, draw.draw.card.card.OUT, draw.draw.card.cv.V423, ["SOUND.csv"])
    segments, = geo.readback(root, pins, draw.draw.OUT, draw.V432, ["SEGMENTS.csv"])
    sources = geo.keyed(bank+more, "request")
    check(len(segments) == 45 and len(sources) == 15 and len(metadata) == 8 and len(clips) == 2, "edit scope")
    for s in stems:
        if s["path"]:
            geo.history.link(pins, Path(s["path"]), s["sha256"])
        yield s["group"], [s["event"]], s["request"], s["sha256"], s["bus"], "v547"
    for s in segments:
        for req in s["requests"].split("|"):
            ref = sources[req]
            geo.history.link(pins, Path(ref["file"]), ref["sha256"])
            yield "38", [s["event"]], req, ref["sha256"], ref["bus"], "v432"
    for item in clips:
        yield item["group"], [item["event"]], item["request"], item["sha256"], "SE", "v557-entry"
    for item in metadata:
        name = item["event"]
        file = root/"production_manifests_v20_frame_grid_20260715/events"/(name+".json")
        prior = geo.pinned(pins, file, originals[str(file)])
        check(prior["event"] == name and len(prior["audio"]) == int(item["inputs"]), "import changed")
        for z in prior["audio"]:
            bus = {"event_audio_component": "SE", "z2d_req_sound": "VOICE"}[z["source"]]
            path = Path(z["path"])
            check(path.name == z["ogg_name"], "legacy name disagreement")
            digest = geo.history.link(pins, path, originals[str(path)])
            yield "4", [name], str(z["request_id"]), digest, bus, "v557-import"
    for group in ("4", "22", "33", "35"):
        ref = watch[group]
        doc = geo.pinned(pins, Path(ref["evidence_path"]), ref["evidence_sha256"])
        if group in ("4", "22"):
            for z in routes:
                if z["group"] != group or z["role"] == "PRIOR_EDIT_PCM":
                    continue
                clip = doc["chapters"][int(z["chapter"])-1]
                names = clip["source_events"] if group == "4" else [clip["event"]]
                geo.history.link(pins, Path(z["source"]), z["sha256"])
                yield group, names, z["request"], z["sha256"], z["role"], "v556-route"
        elif group == "33":
            cue = doc["context"]
            yield group, ["ac0005_001"], str(cue["request"]), cue["se_sha256"], cue["bus"], "v556-title"
        else:
            for z in doc["evidence"]["cues"]:
                check(z["included"] == (z["bus"] == "SE"), "countdown decision")
                if z["included"]:
                    ref = z["source"]
                    geo.history.link(pins, Path(ref["path"]), ref["sha256"])
                    yield group, [], str(z["leaf"]), ref["sha256"], "SE", "countdown-"+str(z["parent"])


def signatures(records):
    ordered = [(int(z["sound_order"]), int(z["command_index"])) for z in records]
    check(ordered == sorted(set(ordered)), "command order")
    return tuple(tuple(z[k] for k in FIELDS) for z in records)


def build(root):
    pins = {}
    plays, sources = geo.readback(root, pins, cat.OUT, V591, ["PLAY.csv", "SOURCES.csv"])
    scope, screen, extra, state = geo.readback(root, pins, *cat.V483,
        ["FAMILY_SCOPE.csv", "FIRST_WATCH.csv", "GROUP_FAMILIES.csv", "SUMMARY.json"])
    watch = geo.keyed(screen, "group")
    owner = {z["family"]: z["group"] for z in screen}
    for ref in extra:
        check(owner.setdefault(ref["family"], ref["group"]) == ref["group"], "group owner")
    check(set(owner) == {z["family"] for z in scope if z["status"].startswith("FIRST_WATCH")}
          and len(owner) == 32 and len(watch) == 30, "review roster")
    groups, files, routes = geo.readback(root, pins, ledger.OUT, imports.V556,
                                          ["GROUPS.csv", "FILES.csv", "ROUTE_INPUTS.csv"])
    directory = Path(state["delivery"])
    check(set(directory.rglob("*.mp4")) == {Path(z["path"]) for z in files} and len(files) == 64, "root drift")
    by_group = geo.keyed(groups, "group")
    for f in files:
        g = by_group[f["group"]]
        path = Path(f["path"])
        geo.history.link(pins, path, f["sha256"])
        check(f["human_approved"] == f["upload"] == "False" and g["payload"] == f["aac"] == g["replay"]
              and f["aac"] == ledger.clock.stream_sha(path, "a:0"), "AAC readback")
    sounds = defaultdict(list)
    for q in plays:
        if q["status"].startswith("FIRST_WATCH"):
            check(q["bus"] in ("SE", "BGM") and q["duration_block"] == "False", "unknown direct sound")
            sounds[q["event"]].append(dict(q, group=owner[q["family"]]))
    _, ops = geo.readback(root, pins, cat.stage.slot.pairs.matrix.CMD, cat.stage.slot.pairs.matrix.V454,
                           ["EVENTS.csv", "COMMANDS.csv"])
    commands = defaultdict(list)
    for z in ops:
        if z["family"] in owner:
            commands[z["event"]].append(z)
    banned = {q["sha256"] for q in plays if q["bus"] == "BGM"} | {
        z["sha256"] for z in sources if z["parent_only"] == "True"}
    calls, matched, retained, voices = [], set(), defaultdict(list), Counter()
    for group, names, req, h, role, origin in edit_sources(root, pins, watch, routes):
        check(h not in banned and role in ("SE", "VOICE"), "music or rejected source")
        if role == "VOICE":
            voices[group] += 1
            continue
        if origin.startswith("countdown-"):
            parent = origin.split("-")[1]
            name, = [e for e, records in sounds.items() for q in records
                     if q["group"] == group and q["parent"] == parent and q["leaf"] == req]
            names = [name]
        hits = witness(group, names, req, h, sounds)
        for q in hits:
            target = q["event"], q["order"], q["command"]
            check(target not in matched, "double-counted SE")
            matched.add(target)
            retained[q["event"]].append(q)
        first = hits[0]
        calls.append(dict(group=group, events="|".join(names), evidence=origin, mix_ref=req,
                          parent=first["parent"], leaf=first["leaf"], sound=first["sound"],
                          sha256=h, mapping=first["mapping"], locations=len(hits)))
    index = defaultdict(list)
    for e in sorted(retained):
        group = retained[e][0]["group"]
        index[group, signatures(commands[e])].append(e)
    table, tags = [], Counter()
    for e, records in sounds.items():
        group = records[0]["group"]
        sig = signatures(commands[e])
        witnesses = index[group, sig]
        check(not retained.get(e) or len(retained[e]) == sum(z["bus"] == "SE" for z in records),
              "partially represented event")
        for q in records:
            if q["bus"] == "BGM":
                tag = "EXCLUDE_MUSIC"
            elif (e, q["order"], q["command"]) in matched:
                tag = "BOUND_EDIT"
            elif witnesses:
                tag = "SAME_DIRECT_COMMANDS"
            else:
                tag = "NOT_REPRESENTED"
            tags[tag] += 1
            table.append(dict(group=group, event=e, key=q["key"], parent=q["parent"], command=q["command"],
                              leaf=q["leaf"], bus=q["bus"], sound=q["sound"], delay_ms=q["delay_ms"],
                              sha256=q["sha256"], mapping=q["mapping"], status=tag,
                              matches="|".join(witnesses) if tag == "SAME_DIRECT_COMMANDS" else "",
                              render_allowed=False))
    deferred = [t for t in table if t["status"] == "NOT_REPRESENTED"]
    check({t["event"] for t in deferred} == {"ac7210_006", "ac7210_007", "ac7210_008"}
          and not {t["sha256"] for t in deferred} & {c["sha256"] for c in calls if c["group"] == "8"},
          "unmapped or incorrectly merged source")
    totals = []
    for group in sorted(watch, key=int):
        mix = [c for c in calls if c["group"] == group]
        links = [t for t in table if t["group"] == group and t["bus"] == "SE"]
        counts = Counter(t["status"] for t in links)
        check((not mix and not voices[group]) == (by_group[group]["basis"] == "ZERO_PCM"),
              "unexpected digital silence")
        totals.append(dict(group=group, family=watch[group]["family"], aac=by_group[group]["payload"],
                           versions=by_group[group]["editions"], edit_refs=len(mix), voice_refs=voices[group],
                           se_sites=len(links), bound=counts["BOUND_EDIT"], repeats=counts["SAME_DIRECT_COMMANDS"],
                           missing=counts["NOT_REPRESENTED"], distinct_se=len({t["sha256"] for t in links}),
                           retained_se=len({c["sha256"] for c in mix}), human_approved=False))
    check(len(totals) == 30 and sum(int(z["versions"]) for z in totals) == 64, "edition scope")
    summary = dict(groups=30, files=len(files), families=len(owner), se_edit_refs=len(calls),
                   voice_refs_screened=sum(voices.values()), direct_site_counts=tags,
                   group_se_sources=sum(z["distinct_se"] for z in totals),
                   represented_se=sum(z["retained_se"] for z in totals),
                   omitted_music_hashes=len(banned)-1, rejected_parent_uses=0, human_approved=False, upload=False,
                   render_allowed=False, media_changed=False,
                   scope="Direct event audio only. Source membership does not establish a full-length play, "
                         "proper timing, native slot mixing, all callbacks, or picture equivalence. "
                         "Grouped cues may be sliced. Voices screened only for disallowed hashes.")
    return fam.stages.policy.outputs(summary, pins, GROUPS=totals, EDIT_REFS=calls, SITES=table, DEFERRED=deferred)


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
