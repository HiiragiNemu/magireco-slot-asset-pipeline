"""Audit all 98 news prefixes using source lengths and two timing hypotheses, without building a mix."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np

from . import audit_native416_news_terminal_pairs as terminal
from . import audit_native416_review_handoffs as pairs
from .audit_final_media_history import check, sha

geo, fam, clocks = terminal.geo, terminal.fam, terminal.previous
OUT = "native416_news_slot_edges_v587_20261216"
V507 = "06E8A1E6B61D099FC675A963F09F05AE20370BEC306D0D969A38543ABEF76C33"
V563 = "8BEF6665F68B2055DA0E199569F3F282D18C234E7BC1B300436B2435287B6820"
SPF = clocks.SPF
END = terminal.END
FAMILY = "ac7205"


def validate_visits(events, routes, dispatcher):
    actual = Counter()
    for z in events:
        for label in z["selector_visits"].split("|"):
            key, row, selector = label.split(":")
            check(key == str(dispatcher), "dispatcher changed")
            actual[row, selector, z["event"]] += 1
    expected = Counter((row["row"], sel, event) for row in routes
                       for sel, event in zip(row["selectors"].split("|"), row["native"].split("|"), strict=True))
    check(expected == actual and set(expected.values()) == {1}, "missing or doubled selector")
    return len(actual)


def commands(root, pins, routes):
    entries, commands = geo.readback(root, pins, pairs.matrix.CMD, pairs.matrix.V454,
                                     ["EVENTS.csv", "COMMANDS.csv"])
    events = [z for z in entries if z["family"] == FAMILY]
    direct = [z for z in commands if z["family"] == FAMILY]
    end = geo.keyed(events, "event")[END]
    check(validate_visits(events, routes, 199) == 318 and len(events) == 22 and
          end["sound_count"] == end["plays"] == end["stops"] == end["other_ops"] == "0" and
          not any(z["event"] == END for z in direct), "terminal command drift")
    check(len(direct) == 35 and all(z["operation"] == "PLAY" and z["bus"] in ("SE", "BGM")
                                    for z in direct), "new sound operation")
    return clocks.entries([dict(z, parent=z["request"], request=z["ref20"]) for z in direct])


def verify_sites(root, pins, table, refs, excluded, pcm, by_name):
    anchors, = geo.readback(root, pins, pairs.OUT, V507, ["PAIRS.csv"])
    old, = geo.readback(root, pins, clocks.base.held.OUT, clocks.base.V559, ["CUES.csv"])
    calls = clocks.entries([z for z in old if z["group"] == "1"])
    compare = clocks.entries([dict(z, request=z["b_request"]) for z in anchors if z["family"] == FAMILY])
    check(len(compare) == 8 and len(calls) == 41, "clock population changed")
    for item in excluded:
        m = table[item["event"], item["request"]]
        check(m["bus"] == "BGM" and m["nominal_slots_1"] == "50" and
              (m["sound_id"], m["delay_ms"]) == (item["sound"], item["start_ms"]) and
              item["status"] == "EXCLUDE_BGM", "unbound music exclusion")
    remaining = {k for k, z in table.items() if z["bus"] == "SE"}
    result = {}
    for key, z in clocks.entries(refs).items():
        c = calls.pop(key)
        local = int(z["local"])
        wave = pcm(z["sha256"])
        check(c["sha256"] == z["sha256"] and c["bus"] == z["bus"] and
              int(c["eos"]) == len(wave) == int(z["samples"]) and c["local"] == z["local"] and
              sha(wave[:int(c["samples"])]) == c["pcm"], "source drift")
        if z["bus"] == "SE":
            m = table[key]
            remaining.remove(key)
            slot = int(m["nominal_slots_1"])
            projected = pairs.clk.event_tick(int(m["delay_ms"]))*800
            check(slot in (3, 4) and m["sound_id"] == c["sound"] and c["basis"] == "event_ms" and
                  by_name[m["ogg"]] == z["sha256"] and local == int(m["delay_ms"])*48, "wrong effect")
            if key in compare:
                v = compare.pop(key)
                check((v["slot"], v["b_sha256"], v["b_parent"], int(v["projected_begin"])) ==
                      (str(slot), z["sha256"], m["parent"], projected) and
                      v["dispatch_proven"] == "False", "same slot control changed")
        else:
            check(z["bus"] == "VOICE" and c["basis"] == "parent_frame" and local % SPF == 0,
                  "not a parent voice")
            projected, slot = local, None
        result[key] = dict(event=z["event"], request=z["request"], bus=z["bus"], slot=slot,
                           cut=int(z["cut_frames"]), raw=z["sha256"], samples=len(wave), ms=local,
                           grid=projected, shift=projected-local, position_only=True)
    check(not calls and not compare and not remaining and
          set(table) == {k for k in result if result[k]["bus"] == "SE"} |
          {(z["event"], z["request"]) for z in excluded}, "request set changed")
    return result


def concurrency(cues):
    """Split at every start and end. Count intersections on the same known nominal slot only."""
    slots = defaultdict(list)
    for c in cues:
        check(0 <= c["start"] < c["end"], "empty or reversed cue")
        if c["slot"] is not None:
            slots[c["slot"]].append(c)
    for slot, members in slots.items():
        cuts = sorted({z[k] for z in members for k in ("start", "end")})
        for i, j in zip(cuts, cuts[1:]):
            active = [z for z in members if z["start"] <= i < z["end"]]
            if len(active) >= 2:
                yield slot, i, j, active


def placements(nodes, sites, clock):
    # Prefix duration is accounted once per parent, never once per cue.
    cursor, out = 0, []
    for pos, event in enumerate(nodes):
        members = [z for z in sites if z["event"] == event]
        sizes = {z["cut"] for z in members}
        check(len(sizes) == 1 and min(sizes) > 0, "missing or inconsistent parent")
        stop = cursor+sizes.pop()*SPF
        for z in members:
            a = cursor+z[clock]
            check(cursor <= a < stop, "cue not inside prefix")
            out.append(dict(z, position=pos, start=a, end=a+z["samples"], parent_end=stop))
        cursor = stop
    return cursor, out


def pressure(cues, pcm):
    # Measure signal coexistence without assuming calls are accepted, mixed or pre-empted.
    seen, spans = set(), []
    for slot, i, j, members in concurrency(cues):
        simultaneous = np.ones(j-i, bool)
        for z in members:
            wave = pcm(z["raw"])[i-z["start"]:j-z["start"]]
            check(len(wave) == j-i, "unbound support")
            simultaneous &= wave.any(axis=1)
        for a, b in combinations(members, 2):
            seen.add((slot, a["event"], a["request"], b["event"], b["request"]))
        spans.append(dict(slot=slot, start=i, end=j, length=j-i, sources=len(members),
                          requests="|".join(z["request"] for z in members),
                          events="|".join(z["event"] for z in members),
                          jointly_nonzero=int(simultaneous.sum()), playback_proven=False))
    return spans, len(seen), sum(k[1] != k[3] for k in seen)


def build(root):
    pins = {}
    routes, = geo.readback(root, pins, *clocks.V365, ["ROUTES.csv"])
    sites, refs, excluded = geo.readback(root, pins, clocks.OUT, terminal.V562,
                                         ["SITES.csv", "REFERENCES.csv", "EXCLUDED.csv"])
    matches, prefix = geo.readback(root, pins, terminal.OUT, V563, ["PAIRS.csv", "PREFIX.csv"])
    table = commands(root, pins, routes)
    pcm, _, names = clocks.audio.fifo.sound_bank(root, pins)
    verified = verify_sites(root, pins, table, sites, excluded, pcm, names)
    check(len(routes) == len(geo.keyed(routes, "row")) == 98 and len(refs) == 466 and len(excluded) == 18,
          "changed route coverage")
    paired = geo.keyed(matches, "row")
    check(len(prefix) == 184 and len(paired) == 40, "missing control")
    tracks, overlaps, endings, cache = [], [], [], {}
    for route in routes:
        row = route["row"]
        nodes = route["retained"].split("|")
        pending = row in paired
        check(route["native"] == "|".join(nodes+([END] if pending else [])), "terminal shift")
        original = [z for z in refs if z["row"] == row]
        if pending:
            control = paired[row]
            check(control["prefix"] == route["retained"] and control["handoff_observed"] == "False" and
                  original == [{k: z[k] for k in original[0]} for z in prefix if z["row"] == row] and
                  not any(z["row"] == row for z in excluded), "terminal route drift")
        for clock in ("ms", "grid"):
            boundary, cues = placements(nodes, verified.values(), clock)
            tag = dict(row=row, clock=clock, terminal=pending, boundary=boundary)
            check([(z["event"], str(z["position"]), z["request"], z["raw"]) for z in cues] ==
                  [(z["event"], z["position"], z["request"], z["sha256"]) for z in original],
                  "unbound source order")
            active = []
            for z in cues:
                if z["end"] <= boundary:
                    continue
                start = boundary-z["start"]
                key = (z["raw"], start)
                if key not in cache:
                    w = pcm(z["raw"])
                    cache[key] = dict(**clocks.extent(w, start), nonzero=int(w[start:].any(axis=1).sum()),
                                      tail_sha256=sha(w[start:]))
                data = cache[key]
                if data["active"]:
                    active.append(z["request"])
                endings.append(dict(**tag, event=z["event"], request=z["request"], slot=z["slot"],
                                    bus=z["bus"], adjacent=z["parent_end"] == boundary, **data))
            spans, pairs_count, across = pressure(cues, pcm)
            overlaps.extend(tag | s for s in spans)
            tracks.append(dict(**tag, sites=len(cues), pairs=pairs_count, cross=across,
                               peak_sources=max((s["sources"] for s in spans), default=1),
                               triples=sum(s["sources"] == 3 for s in spans), active="|".join(active),
                               observed=False, apply=False))
    index = {(z["clock"], z["row"]): z for z in tracks}
    results = []
    for label in ("ms", "grid"):
        selected = [z for z in tracks if z["clock"] == label and z["terminal"]]
        for z in selected:
            ctrl = index[label, paired[z["row"]]["control"]]
            check(ctrl == (z | dict(terminal=False, row=ctrl["row"])), "unmatched endpoint control")
        triples = [z["row"] for z in selected if z["triples"] == 2]
        check(Counter(z["triples"] for z in selected) == {0: 24, 1: 10, 2: 6} and
              sum(z["pairs"] for z in selected) == 114 and sum(z["cross"] for z in selected) == 74 and
              Counter(z["active"] for z in selected) == {"": 30, "10389": 2, "8310": 8}, "terminal risk drift")
        tails = [z for z in endings if z["clock"] == label and z["terminal"]]
        check(len(tails) == 12 and all(z["adjacent"] for z in tails) and
              {z["request"] for z in tails if z["nonzero"] == 0} == {"10388"}, "unexpected tail")
        results.append(dict(clock=label, terminal_rows=len(selected), twice_three=triples,
                            terminal_pairs=sum(z["pairs"] for z in selected),
                            cross_parent_pairs=sum(z["cross"] for z in selected),
                            silent_rows=[z["row"] for z in tails if not z["nonzero"]],
                            effect_rows=[z["row"] for z in selected if z["active"] == "10389"],
                            voice_rows=[z["row"] for z in selected if z["active"] == "8310"]))
    summary = dict(group=1, routes=len(routes), sites=len(verified), references=len(refs), omitted_music=len(excluded),
                   projections=results, direct_commands_at_018=0, stop_known=False, render_allowed=False,
                   human_approved=False, upload=False, still_held=True, media_changed=False,
                   scope="Two clocks in samples: ms uses authored delay; grid uses first due tick. Contiguous parent "
                         "lengths, no preemption. Same nominal slot does not prove a play, stop, or mix.")
    return fam.stages.policy.outputs(summary, pins, SITES=list(verified.values()), ROUTES=tracks,
                                     INTERSECTIONS=overlaps, ENDS=endings)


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
