"""Separate branch aliases, selected narratives and texture request repeats for groups 07 and 08."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import struct
from zipfile import ZipFile

from . import audit_native416_player_loops as player
from . import audit_native416_release_order as order
from . import audit_native416_secondary_mix_replay as audio
from .audit_final_media_history import check, sha

audit, rocket, geo, history = audio.audit, audio.rocket, audio.geo, audio.history
OUT = "native416_branch_media_units_v411_20261213"
V410 = "D49ED326F51B0B7588F7CF0745A085FB2B87257753A0E02A036443C76B13A6E6"
V376 = "721ADD0A92359FDCB057DAAA663AE3EA7D79E73E0EA83631F350D5E2CA6F754C"
V349 = "4BC69CB1323F7680D06C5B2B3516A9321A984E2226B693D8DEB27B8D3ED012C9"
FAMILIES = {7: "ac7206", 8: "ac7210"}


def native(root, pins):
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", player.sc.DIRECT)
    module = geo.pinned(pins, root/player.index.release.CENSUS/"SUMMARY.json",
                        player.index.hosts.CENSUS)["inputs"]["binary"]
    prior, = geo.readback(root, pins, player.OUT, V349, ["NATIVE.csv"])
    check(len(prior) == 72 and player.native_chain(pins, direct, Path(module["path"])) == prior,
          "different movie player")
    with ZipFile(direct["apk"]) as z:
        data = z.read("assets/gdb.bin")
    check(sha(data) == direct["members"]["gdb"], "other cut data")
    return data


def routes(rows, events, selected):
    seen, paths = defaultdict(set), defaultdict(list)
    trace = []
    for r in rows:
        n = int(r["group"])
        if n not in FAMILIES:
            continue
        positions = json.loads(r["selectors"])
        path = r["events"].split(">")
        check(r["family"] == FAMILIES[n] and positions == sorted(set(positions)), "unordered selectors")
        for e, s in zip(path, positions, strict=True):
            check(e in events and events[e]["family"] == r["family"], "wrong family")
            seen[e].add((int(r["row"]), s))
        included = [e for e in path if e in selected]
        missing = [e for e in path if e not in selected]
        check(included == [e for e in selected if e in path] and
              missing == [k.split(":")[0] for k in r["deferred"].split("|") if k], "route coverage changed")
        paths[tuple(path)].append(r["row"])
        trace.append(dict(group=n, row=r["row"], selectors=r["selectors"], path=r["events"],
                          covered=">".join(included), deferred=r["deferred"]))
    check(set(seen) == set(events) and all({tuple(map(int, pair.split(":"))) for pair in row["routes"].split("|")}
                                           == seen[e] for e, row in events.items()), "selector mismatch")
    for t in trace:
        t["same_event_sequence_rows"] = ",".join(paths[tuple(t["path"].split(">"))])
    for group, length in ((7, 40), (8, 5)):
        check(sorted(int(t["row"]) for t in trace if t["group"] == group) == list(range(length)),
              "duplicate or missing DirInfo row")
    return trace, len(paths)


def difference(actual, expected):
    check(actual and expected, "empty picture timeline")
    count = min(len(actual), len(expected))
    mismatches = [i for i in range(count) if actual[i] != expected[i]]
    return dict(compared=count, differing=len(mismatches), first_difference=mismatches[0] if mismatches else "",
                unrepresented_in_cut=len(actual)-count, after_edit=len(expected)-count,
                missing_unique_in_edit=len(set(expected)-set(actual)), unique_outside_cut=len(set(actual)-set(expected)))


def origin(host, cut, data):
    point = int(cut["address"], 16)
    raw = data[point:point+8+struct.unpack_from("<I", data, point+4)[0]]
    check(sha(raw) == cut["sha256"] and host["address"] == cut["address"] and
          host["cut_frames"] == cut["cut_frames"] and host["cut_offset"] == host["start"] == "0" and
          host["cut"] == host["event"] == cut["event"] and host["scene"] == host["cut"], "cut drift")
    n = int(host["frames"])
    if int(host["loop"]):
        return player.parent_frames(host, raw)
    # A zero loop point by itself does NOT authorize a repeat. Only accept the precise type 1 control.
    key = int(host["key_offset"])
    check(n == 30 and int(host["cut_frames"]) == 100 and host["status"] == "STRUCTURAL_KEY" and
          json.loads(host["flags"]) == [0, 1, 1] and json.loads(host["fields"]) == [0, 29]*3+[-1] and
          4 <= key <= len(raw)-32 and struct.unpack_from("<I7f4B", raw, key-4) ==
          (1, 0, 29, 0, 29, 0, 29, -1, 0, 1, 1, 0), "not the bounded nonloop case")
    return [player.loops.scene_frame_at(event_frame=i, key_start_frame=0, scene_start_frame=0,
            scene_end_frame_inclusive=n-1, scene_loop_frame=0, motion_mode=1) for i in range(100)]


def event_clock(key, chosen, bin_data, cut, hosts, layers, frames):
    selected = {r["identity"] for r in chosen}
    matches = [x for x in layers if x["event"] == key and x["identity"] in selected]
    host, = {v["host"] for v in matches}
    parent, = [h for h in hosts if h["event"] == key and h["host"] == host]
    ticks = origin(parent, cut, bin_data)
    intervals = [x for x in layers if x["event"] == key and x["host"] == host]
    source, edit, ids = [], [], []
    for t in intervals:
        i, j = int(t["first"]), int(t["end"])
        check(i == len(source) and len(frames[t["identity"]]) == j-i and
              (t["width"], t["height"]) == ("416", "232"), "not a complete primary span")
        source.extend(frames[t["identity"]])
        ids.append(t["identity"])
    check(len(source) == int(parent["frames"]) and len(ids) == int(parent["layers"]), "scene gap")
    for s in chosen:
        check(len(edit) == int(s["start"])-int(chosen[0]["start"]), "edited span discontinuity")
        edit.extend(frames[s["identity"]])
        edit.extend([edit[-1]]*int(s["hold"]))
    expected = [source[i] for i in ticks]
    return dict(group=chosen[0]["group"], event=key, raw_layers="|".join(ids), host=host, cut=len(ticks),
                scene=len(source), mode=json.loads(parent["flags"])[1], loop=int(parent["loop"]),
                edited=len(edit), source_pairs=len(set(source)), unselected_pairs=len(set(source)-set(edit)),
                **difference(edit, expected), request_sha256=sha("".join(expected).encode()),
                edited_sha256=sha("".join(edit).encode()))


def signature(parts, sounds, text):
    check(parts and sounds, "empty edit unit")
    start = int(parts[0]["start"])
    def digest(value):
        return sha(history.json_bytes(value))
    picture = digest([(s["pairs_sha256"], int(s["end"])-int(s["start"])) for s in parts])
    def bus(name):
        return digest([(x["pcm_sha256"], int(x["start"])-start*1600, int(x["samples"])) for x in sounds
                       if x["bus"] == name])
    return dict(picture=picture, voice=bus("VOICE"), effects=bus("SE"), captions=digest(text),
                presentation=digest([picture, int(parts[-1]["hold"]), bus("VOICE"), bus("SE"), text]))


def read_captions(q, pins):
    doc = geo.pinned(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    folder = Path(q["evidence_path"]).parent
    if int(q["group"]) == 8:
        ref = doc["source_evidence"]
        prior = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
        check(doc["captions"] == prior["captions"], "different captions")
        folder = Path(ref["path"]).parent
    captions = defaultdict(list)
    for name, digest in sorted(doc["captions"]["sidecars"].items()):
        path = folder/name
        history.link(pins, path, digest)
        for c, page in zip(rocket.grid.exits.parse_srt(path), doc["captions"]["page_windows"], strict=True):
            captions[page["event"]].append((name, c["text"], page["requests"]))
    return captions


def run_audit(root):
    pins, selected, by_event = {}, {}, defaultdict(list)
    queue, = audit.signed(root, pins, rocket.OUT, audio.V409, "FIRST_WATCH.csv")
    sections, = audit.signed(root, pins, audit.OUT, rocket.V408, "SECTIONS.csv")
    cues, = geo.readback(root, pins, audio.OUT, V410, ["CUES.csv"])
    route_rows, = geo.readback(root, pins, order.OUT, V376, ["ROUTES.csv"])
    cuts, hosts, events = geo.readback(root, pins, audit.cz.sc.OUT, audit.cz.V320,
                                      ["CUTS.csv", "HOSTS.csv", "EVENTS.csv"])
    events = {x["event"]: x for x in events if x["family"] in FAMILIES.values()}
    layers, db, packs = audit.sources(root, pins)
    bin_data = native(root, pins)
    captions = {}
    for n, family in FAMILIES.items():
        q, = [x for x in queue if x["family"] == family and int(x["group"]) == n]
        history.link(pins, Path(q["review_file"]), q["sha256"])
        captions.update(read_captions(q, pins))
        for x in sections:
            if int(x["group"]) == n:
                selected.setdefault(x["event"], []).append(x)
        for c in cues:
            if int(c["group"]) == n:
                by_event[c["event"]].append(c)
    trace, paths = routes(route_rows, events, selected)
    check(len(trace) == 45 and paths == 25 and len(selected) == 19 and set(selected) == set(by_event),
          "different story roster")
    frames, results, units = {}, [], []
    for e, parts in selected.items():
        for item in parts:
            key = item["identity"]
            if key not in frames:
                _, frames[key], opaque, sfa = audit.original(db[key], packs)
                check(opaque == len(frames[key]) and not sfa, "unexpected overlay or embedded sound")
            check(sha("".join(frames[key]).encode()) == item["pairs_sha256"], "wrong source stream")
        if e == "ac7210_002":
            _, frames["patch:1527"], _, _ = audit.original(db["patch:1527"], packs)
        cut, = [x for x in cuts if x["event"] == e and x["role"] == "primary"]
        results.append(event_clock(e, parts, bin_data, cut, hosts, layers, frames))
        units.append(dict(group=parts[0]["group"], event=e, first=parts[0]["start"],
                          hold=parts[-1]["hold"], **signature(parts, by_event[e], captions.get(e, []))))
    aliases = []
    for a, b in [("patch:1517", "patch:1518"), ("patch:1526", "patch:1527")]:
        check(db[a]["raw_sha256"] == db[b]["raw_sha256"] and frames[a] == frames[b] and
              len(set(frames[a])) == len(frames[a]) == 30, "unproven repeat")
        aliases.append(dict(first=a, second=b, raw_sha256=db[a]["raw_sha256"], frames=30,
                            selected_occurrences=sum(t["identity"] in (a, b) for v in selected.values() for t in v)))
    pairs = [dict(first=x["event"], second=y["event"], same_voice=x["voice"] == y["voice"],
                  same_captions=x["captions"] == y["captions"], same_effect_pcm=x["effects"] == y["effects"])
             for i, x in enumerate(units) for y in units[i+1:] if x["picture"] == y["picture"]]
    check(len(pairs) == 6 and not any(x["same_voice"] or x["same_captions"] for x in pairs)
          and len({x["presentation"] for x in units}) == 19, "duplicate or different scope")
    check(all(not x["unselected_pairs"] for x in results) and
          [x["selected_occurrences"] for x in aliases] == [2, 1], "missing base units or changed alias use")
    postponed = [dict(event=k, family=events[k]["family"], routes=events[k]["routes"],
                      dimensions=";".join(sorted({x["width"]+"x"+x["height"] for x in layers
                                                  if x["event"] == k and x["identity"]})),
                      unresolved="|".join(x["authored"] for x in layers if x["event"] == k and not x["identity"]),
                      controls=events[k]["overlays"], status="NOT_IN_CURRENT_EDIT") for k in sorted(events.keys()-selected.keys())]
    check({x["event"] for x in postponed} ==
          {"ac7206_015", "ac7210_006", "ac7210_007", "ac7210_008"}, "different exclusions")
    summary = dict(dir_rows=len(trace), distinct_event_paths=paths, events=len(events), current_units=len(units),
                   unique_picture_sequences=len({x["picture"] for x in units}), shared_picture_pairs=len(pairs),
                   distinct_presentations=len({x["presentation"] for x in units}), postponed_events=len(postponed),
                   postponed_rows=sum(bool(x["deferred"]) for x in trace),
                   differing={x["event"]: x["differing"] for x in results if x["differing"]},
                   outside=sum(x["unrepresented_in_cut"] for x in results), after_edit=sum(x["after_edit"] for x in results),
                   verified_native_player_sites=72, title_and_effects_included=False, rendered=False,
                   native_delivery_proven=False, playlist=rocket.NAME, approved=False, upload=False)
    return audit.legacy.br.speech.previous.policy.outputs(summary, pins, ROUTES=trace, DEFERRED=postponed,
        BASE_CLOCKS=results, UNITS=units, PICTURE_PAIRS=pairs, REPEATED_SOURCES=aliases)


def run(root, mode):
    out = run_audit(root)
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
