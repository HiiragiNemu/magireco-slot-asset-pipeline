"""Clip-relative and event-relative starts for earlier silent files, including ac1203.
The windows describe layout records only, not decoded playback, loop counts or edit rights.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import slot_delivery_balance_v642 as b

check, index = b.check, b.index
OUT = "slot_plate_event_bounds_v643_20261220"
PINS = {k: b.PINS[k] for k in (320, 632, 633, 635, 639, 640)}
PINS[642] = (b.OUT, "440894086A612675483FF9A9882DAE5186DDA7A775E24BC412F7578763FB054D")
F = "ac1203"


def bounds(first, end, offset, length, parent):
    check(0 <= offset <= first < end and length > 0 and parent > 0, "window")
    return dict(local_first=first-offset, local_end=end-offset, cut_end=offset+length,
                past_cut=max(0, end-max(first, offset+length)),
                past_parent=max(0, end-max(first, parent)))


def spans(windows, limit):
    """Count first-pass coverage per plane, not total frames from simultaneous layers."""
    check(limit > 0, "parent")
    edges = Counter({0: 0, limit: 0})
    for a, end in windows:
        check(0 <= a < end, "invalid span")
        edges[min(a, limit)] += 1
        edges[min(end, limit)] -= 1
    start = n = overlap = absent = 0
    for end, delta in sorted(edges.items()):
        if n == 0:
            absent += end-start
        if n > 1:
            overlap += end-start
        n += delta
        start = end
    check(n == 0, "unbalanced")
    return absent, overlap


def host_key(row):
    return tuple(row[k] for k in ("event", "role", "scene", "cut", "cut_offset", "cut_frames", "address", "host"))


def audit(src):
    lookup = index(src.rows(633, "OTHER"), "identity")
    selected = {x["identity"]: x for x in src.rows(642, "OTHER_QUEUE") if x["check"] == "CHECK_EVENT_LAYER"}
    expected = src.rows(320, "HOSTS")
    hosts = {host_key(x): x for x in expected}
    cuts = {(x["event"], x["role"]): x for x in src.rows(320, "CUTS")}
    check(len(hosts) == len(expected) and len(cuts) == len(src.rows(320, "CUTS")), "ambiguous parent")
    held = {x["family"] for x in src.rows(640, "暂缓与隔离")} | b.policy.BANNED
    positions, sites = [], defaultdict(list)
    for x in src.rows(320, "LAYERS"):
        k = x["identity"]
        if k not in selected:
            continue
        ev = x["event"]
        ref = lookup[k]
        host = hosts[host_key(x)]
        cut = cuts[ev, x["role"]]
        primary = cuts[ev, "primary"]
        a, end = int(x["first"]), int(x["end"])
        h = int(host["start"])
        check(ref["name"] == x["authored"] == x["source"] == selected[k]["name"]
              and ref["frames"] == x["source_frames"] and ref["dims"] == x["width"]+"x"+x["height"]
              and ref["status"] == "CHECK_CONTEXT" and ref["audio"] in {"ABSENT", "ZERO"}
              and host["host"] in ref["hosts"].split("|") and host["status"] == x["status"] == "STRUCTURAL_KEY"
              and all(cut[t] == x[t] for t in ("cut", "family", "scene", "cut_frames", "cut_offset"))
              and primary["cut_offset"] == "0" and h <= a < end <= h+int(host["frames"])
              and end-a == int(x["layout_frames"]), "source or cut: " + k)
        record = dict(identity=k, name=x["source"], family=x["family"], event=ev, host=x["host"],
                      role=x["role"], size=ref["dims"], xy=x["xy"], source_frames=int(ref["frames"]),
                      layout=end-a, source_minus_layout=int(ref["frames"])-(end-a), first=a, end=end,
                      cut_offset=int(x["cut_offset"]), cut_frames=int(x["cut_frames"]),
                      parent_frames=int(primary["cut_frames"]), host_frames=int(host["frames"]),
                      loop_key=int(host["loop"]), calls=int(host["calls"]), caller_held=x["family"] in held,
                      **bounds(a, end, int(x["cut_offset"]), int(x["cut_frames"]), int(primary["cut_frames"])),
                      cut_sha256=cut["sha256"], host_sha256=host["sha256"], source_sha256=ref["source_sha256"],
                      apply_offset_again=False, event_exact=False, render=False)
        positions.append(record)
        sites[k].append(record)
    check(sites.keys() == selected.keys() and len(selected) == 166 and len(positions) == 426, "linked items")
    actions = []
    for k, item in selected.items():
        rows = sites[k]
        restricted = any(y["caller_held"] for y in rows)
        side = item["size"] == "192x320"
        check(set(item["events"].split("|")) == {y["event"] for y in rows}, "event mismatch")
        if side:
            check(not restricted and all(y["role"] == "primary" and y["xy"] == "[240.0, 400.0]"
                      and not (y["calls"] or y["past_cut"] or y["source_minus_layout"]) for y in rows),
                  "secondary display mismatch")
        result = ("BLOCKED_CALLER" if restricted else "SUB_DISPLAY_REVIEW" if side else
                  "SOURCE_LENGTH_NOT_LAYOUT" if any(y["source_minus_layout"] for y in rows) else
                  "PAST_CUT" if any(y["past_cut"] for y in rows) else "SCENE_OR_EFFECT_REVIEW")
        actions.append(dict(identity=k, name=item["name"], owner=item["owner"], size=item["size"],
                            frames=int(item["frames"]), sites=len(rows), action=result,
                            events=item["events"], source_sha256=lookup[k]["source_sha256"], render=False))
    return positions, actions, cuts


def family(src, cuts):
    events = {x["event"]: x for x in src.rows(320, "EVENTS") if x["family"] == F}
    matrix = index(src.rows(640, "记录/事件条件2966项"), "event")
    selected = [z for z in src.rows(320, "LAYERS") if z["family"] == F]
    links = index(src.rows(642, "SOURCES"), "identity")
    named = index(src.rows(642, "SOURCES"), "name")
    calls = [x for x in src.rows(632, "CALLS") if x["family"] == F]
    side = index([x for x in src.rows(320, "SECONDARY") if x["family"] == F], "event")
    tail = [x for x in src.rows(639, "TAILS") if x["family"] == F and x["model"] != "projected"]
    cases, options = [], defaultdict(dict)
    for ev, row in events.items():
        for pair in row["routes"].split("|"):
            selector, slot = map(int, pair.split(":"))
            check(slot not in options[selector], "duplicate slot")
            options[selector][slot] = ev
        timeline = cuts[ev, "primary"]
        limit = int(timeline["cut_frames"])
        layers = [x for x in selected if x["event"] == ev]
        core = [x for x in layers if x["role"] == "primary" and x["width"] in {"416", "512"}]
        next_layer = [x for x in layers if x["role"] == "secondary"]
        for x in layers:
            if x["identity"]:
                item = links[x["identity"]]
                check(item["name"] == x["source"] and item["frames"] == x["source_frames"]
                      and item["size"] == x["width"]+"x"+x["height"], "bad link")
            else:
                check(x["status"] == "NO_TABLE_NAME" and x["source"] not in named, "unknown source changed")
        check(len({x["width"] for x in core}) <= 1 and
              {x["identity"] for x in layers if x["width"] == "416"} ==
              set(filter(None, matrix[ev]["sources"].split("|"))), "matrix mismatch")
        gaps, overlap = spans([(int(x["first"]), int(x["end"])) for x in core], limit)
        extra = cuts.get((ev, "secondary"))
        check(bool(extra) == bool(next_layer) == (ev in side), "secondary scope")
        if extra:
            start = int(extra["cut_offset"])
            check(start == int(side[ev]["frame"]) == min(int(x["first"]) for x in next_layer)
                  and int(side[ev]["sample"]) == start*1600 and side[ev]["bus"] == "SE"
                  and max(int(x["end"]) for x in next_layer) == start+int(extra["cut_frames"]),
                  "secondary start")
        voices = [x["request"] for x in calls if x["event"] == ev and x["bus"] == "VOICE"]
        if ev in {x["event"] for x in calls}:
            check(len(voices) == int(matrix[ev]["voice"]), "missing voice")
        cases.append(dict(event=ev, selector_slots=row["routes"], control=row["control"],
                          primary_frames=limit, primary_cut_sha256=timeline["sha256"],
                          main_size=links[core[0]["identity"]]["size"] if core else "NO_PRIMARY_MOVIE",
                          first_pass_gap=gaps, simultaneous_frames=overlap,
                          primary_ids="|".join(x["identity"] for x in core),
                          sub="|".join(x["identity"] for x in layers if x["width"] == "192"),
                          absent_names="|".join(x["source"] for x in layers if not x["identity"]),
                          secondary=row["secondary"], secondary_first=extra["cut_offset"] if extra else "",
                          secondary_end=start+int(extra["cut_frames"]) if extra else "",
                          secondary_se=side[ev]["request"] if extra else "",
                          matrix_voice_count=int(matrix[ev]["voice"]), v632_voice_ids="|".join(voices),
                          signals_after_parent="|".join(x["request"] for x in tail
                                                       if x["event"] == ev and x["parent_verdict"] == "SIGNAL"),
                          issue=matrix[ev]["issue"], fill_by_filename=False, render=False))
    known = {int(x["row"]): x["assignments"] for x in src.rows(632, "ROUTES") if x["family"] == F}
    routes = []
    for selector, cells in sorted(options.items()):
        text = "|".join(f"{i}:{e}" for i, e in sorted(cells.items()))
        check(selector not in known or known[selector] == text, "selector assignment")
        routes.append(dict(selector=selector, cells=text, in_v632=selector in known,
                           slot_order_is_playback=False, render=False))
    check(set(options) == set(range(12)) and set(known) == set(range(11)) and
          options[11] == {0: "ac1203_018", 2: "ac1203_019"} and len(cases) == 21, "selector scope")
    event = index(cases, "event")
    orphan = named["ac1203_005_c01_MR"]
    check(int(orphan["frames"]) == event["ac1203_005"]["first_pass_gap"] == 29
          and orphan["named_in_320"] == "0" and orphan["disposition"] == "416_NO_EVENT_PLACEMENT"
          and event["ac1203_018"]["simultaneous_frames"] == 1
          and event["ac1203_020"]["primary_frames"] == event["ac1203_021"]["primary_frames"] == 80
          and len(side) == 7, "unexpected boundary")
    return cases, routes


def run(root, mode):
    src = b.fx.w.base.captions.Sources(root, PINS)
    places, decisions, cuts = audit(src)
    events, selectors = family(src, cuts)
    stats = dict(version=643, pins=PINS, records=len(places), sources=len(decisions),
                 actions=Counter(x["action"] for x in decisions),
                 sites_by_size=Counter(x["size"] for x in places),
                 positive_adjustments=sum(x["cut_offset"] > 0 for x in places),
                 clipped_first_pass=sum(x["past_cut"] > 0 for x in places),
                 ac1203_sizes=Counter(x["main_size"] for x in events), ac1203_events=len(events),
                 ac1203_selector_rows=len(selectors), order_proven=False, unplaced_29f_still_blocked=True,
                 render=False, approved=False, upload=False)
    check(stats["positive_adjustments"] == 6 and stats["clipped_first_pass"] == 3
          and stats["actions"]["SUB_DISPLAY_REVIEW"] == 34, "windows")
    b.fx.w.z.publish(root, OUT, mode, stats, {"POSITIONS": places, "ACTIONS": decisions,
                                            "AC1203": events, "SELECTORS": selectors})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--mode", choices=("plan", "build", "verify"), default="plan")
    args = cli.parse_args()
    run(args.root.resolve(strict=True), args.mode)
