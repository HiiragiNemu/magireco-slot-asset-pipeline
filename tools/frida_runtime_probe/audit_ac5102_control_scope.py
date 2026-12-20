"""ac5102: separate the request for column 7 from actual control and audible stop clocks."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import audit_ac5102_pattern_alignment as align
from . import audit_ac5102_voice_boundaries as bounds
from .audit_final_media_history import check, sha

geo, fam, stages, cat = align.geo, align.fam, align.stages, align.cat
OUT = "ac5102_control_scope_v523_20261216"
V522 = "9D24808303FA49755E5608174CDFF22A3B7D8C33018CF5D2FE807947E5B369A7"
V452 = "9D2F2779A6B13DFFEF3417B852C2B9A82B357FD363EC555A2AF0D004B1B78777"


def switch(row, previous):
    check(set(row) in ({0, 4}, {0, 2, 4}, {0, 4, 7}, {0, 2, 4, 7}) and
          previous in row and previous != 7, "invalid previous effective column")
    # Independent queries. The object can also keep its previous index (not modeled).
    selected, event = cat.old.lookup(row, 7)
    if selected == previous:
        return "SAME_INDEX", event
    return ("CONTROL" if selected == 7 else "ACTION"), event


def identify(cmd, spec, event):
    check(event["event"] == cmd["event"] == spec["event"] and
          event["event_key"] == cmd["event_key"] == spec["event_key"] and
          event["sound_count"] == "1" and event["stop_without_play"] == "True" and
          cmd["operation"] == spec["operation"] == "STOP_MASK" and
          cmd["sound_order"] == spec["sound_order"] == "0" and
          cmd["command_index"] == spec["command"] == "0" and
          cmd["request"] == spec["parent"] == event["requests"] and cmd["delay_ms"] == "0" and
          (int(cmd["raw_w0"], 16) | (int(cmd["raw_w1"], 16) << 32)) == int(spec["mask"], 16),
          "control join")
    return set(bounds.stop_slots(spec))


def build(root):
    pins = {}
    pos, = geo.readback(root, pins, align.OUT, V522, ["POSITIONS.csv"])
    details, = geo.readback(root, pins, "ac5102_selection_audit_v452_20261216", V452, ["EVENTS.csv"])
    placements, = geo.readback(root, pins, "ac5102_content_closure_v461_20261216", align.V461, ["PLACEMENTS.csv"])
    events, commands = geo.readback(root, pins, "native416_event_commands_v454_20261216",
                                    cat.V454, ["EVENTS.csv", "COMMANDS.csv"])
    high, = geo.readback(root, pins, "native416_fade_dispatch_v506_20261216", bounds.V506, ["STOP_HIGH.csv"])
    meta = geo.keyed(details, "event")
    masks = geo.keyed([z for z in high if z["family"] == "ac5102"], "event")
    records = geo.keyed([z for z in events if z["family"] == "ac5102"], "event")
    stops = geo.keyed([z for z in commands if z["family"] == "ac5102" and z["operation"] == "STOP_MASK"], "event")
    grid, audio = defaultdict(dict), defaultdict(list)
    for z in pos:
        i, c, e = int(z["row"]), int(z["column"]), z["event"]
        check(c not in grid[i] and meta[e]["column"] == str(c) and
              f"142:{i}:{c}" in records[e]["selector_visits"].split("|"), "unbound placement")
        grid[i][c] = e
    for z in placements:
        check(z["column"] == meta[z["event"]]["column"] != "7", "unexpected playback")
        audio[z["event"]].append(z)
    check(set(grid) == set(range(180)) and len(pos) == 650 and len(placements) == 732 and
          masks.keys() == stops.keys() == {g[7] for g in grid.values() if 7 in g} and
          set(audio) | set(masks) == set(meta) == set(records), "incomplete controls")
    controls = {e: identify(cmd, masks[e], records[e]) for e, cmd in stops.items()}
    for e in controls:
        check(meta[e]["native"] == "0" and meta[e]["status"] == "NO_LOCAL_LAYERS_KEEP_CONTEXT",
              "unexpected control layers")
    queries, associations, sources, tails = [], [], [], []
    for i, g in sorted(grid.items()):
        action, control = g[4], g.get(7, "")
        check((not control) == (meta[action]["signal"] == "@MCB"), "unexpected no-button path")
        for prior in sorted(set(g)-{7}):
            state, event = switch(g, prior)
            queries.append(dict(row=i, prior_column=prior, prior_event=g[prior], request=7,
                                effective_column=7 if control else 4, event=event, outcome=state,
                                new_request_candidate=state != "SAME_INDEX", observed=False))
        slots = controls.get(control, set())
        associations.append(dict(row=i, action=action, control=control, signal=meta[action]["signal"],
                                 parent_frames=meta[control]["frames"] if control else "",
                                 mask=masks[control]["mask"] if control else "",
                                 request=stops[control]["request"] if control else "",
                                 stop_time="UNKNOWN" if control else "NO_LOCAL_STOP",
                                 cut_allowed=False))
        for col, e in sorted(g.items()):
            if col == 7:
                continue
            for z in audio[e]:
                slot = int(z["slot"])
                status = ("NO_LOCAL_STOP" if not control else
                          "IN_MASK" if slot in slots else "OUTSIDE_MASK")
                a = dict(row=i, col=col, event=e, bus=z["bus"], request=z["request"], slot=slot,
                         start=z["start"], end=int(z["start"])+int(z["samples"]),
                         past_parent=z["past_parent"], control=control, relation=status,
                         active_at_switch="UNKNOWN", audible_stop="UNKNOWN", authorize_trim=False)
                sources.append(a)
                if z["bus"] == "VOICE" and int(z["past_parent"]) > 0:
                    tails.append(a)
    special = [z for z in associations if z["request"] == "73"]
    exempt = [z for z in sources if z["relation"] == "OUTSIDE_MASK" and z["slot"] == 3 and z["col"] == 4]
    check([z["row"] for z in special] == [62, 66, 71] and
          [(z["row"], z["request"]) for z in exempt] == [(62, "1559"), (66, "1559"),
                                                         (66, "1563"), (71, "1559")], "slot 3 exception")
    check(all(z["relation"] != "IN_MASK" for z in sources if z["slot"] in (25, 28, 29, 30)) and
          [(z["row"], z["request"], int(z["past_parent"])) for z in tails if z["col"] == 4]
          == [(144, "4077", 24327), (157, "4077", 24327)], "tail identity")
    summary = dict(rows=len(grid), controls=len(controls), positions=len(sources), voice_overruns=len(tails),
                   switch_from_prior=Counter(z["outcome"] for z in queries),
                   stop_rows=Counter(z["request"] or "NONE" for z in associations),
                   slot3_exception_rows=[z["row"] for z in special],
                   control_lengths=Counter(meta[e]["frames"] for e in controls),
                   mask_scope=Counter(z["relation"] for z in sources),
                   scope="All prior-position comparisons are independent. Delay zero starts at a received "
                         "control. No inferred elapsed time, acceptance, active slot, fade or trim.",
                   render_allowed=False, human_approved=False, upload=False)
    return stages.policy.outputs(summary, pins, ROWS=associations, QUERIES=queries, SOURCES=sources, VOICE_TAILS=tails)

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
