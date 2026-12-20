"""Bind ac7205's optional terminal to its matched prefix; don't confuse replacement layers with a stop."""
import argparse
from collections import Counter
from pathlib import Path

from . import audit_native416_news_route_clocks as previous
from .audit_final_media_history import check, sha

geo, fam, stages, END = previous.geo, previous.fam, previous.stages, previous.DEFER
OUT = "native416_news_terminal_pairs_v563_20261216"
V562 = "A068BE6378CD41A6402D41EFA0898DD67090E5848E2B822A2A77A0C4A48F34FC"
V532 = ("ac0912_counter_scope_v532_20261216", "78E96966622251D3A797AC7C7BA90FE235EC0BCDAD11DF42A4101004C44DCDA6")
V535 = ("ac0912_counter_roots_v535_20261216", "B7B9FE1BFCFFDE3BCD7C6FF3325BE1729A95B38154CB7A37506A778B6E2ECD1F")
V536 = ("native416_counter_neighbours_v536_20261216", "E152041C667DFD14EDA17E536844CC68093EFAB9C18E8D6892D5F2F69F87DDE5")
V537 = ("native416_counter_reentry_v537_20261216", "5F582D15E5C687211224F4A3E00F6117623239F25E696BEEA07048FF45C61F71")


def endpoint(routes, row, visit):
    native = row["native"].split("|")
    selectors = row["selectors"].split("|")
    check(native[-1] == END and END not in native[:-1] and selectors[-1] == "6" and
          row["retained"] == "|".join(native[:-1]), "changed endpoint")
    path = "|".join(f"{s}:{e}" for s, e in zip(selectors, native, strict=True))
    check(visit["registered"] == path and visit["event"] == visit["final_event"] == END and
          visit["row"] == row["row"] and visit["asked"] == visit["effective"] == visit["col"] == "6"
          and visit["layer"] == "27" and visit["kind"] == "199" and visit["role"] == "FINAL_IF_CHANGED"
          and visit["observed"] == visit["playback_proven"] == "False", "path not a conditional registration")
    matched = [x for x in routes if x["native"] == row["retained"]]
    check(len(matched) == 1 and matched[0]["selectors"].split("|") == selectors[:-1]
          and matched[0]["terminal_deferred"] == "False", "missing or ambiguous control")
    return matched[0]["row"], native[-2]


def states(scene):
    slots, values = scene["touched"].split("|"), scene["states"].split("|")
    check(len(slots) == len(set(slots)), "duplicate slot")
    return dict(zip(slots, values, strict=True))


def structure(root, pins):
    ev, cuts, layers = geo.readback(root, pins, *previous.V320, ["EVENTS.csv", "CUTS.csv", "LAYERS.csv"])
    scenes, = geo.readback(root, pins, *V536, ["SCENES.csv"])
    events, = geo.readback(root, pins, *V532, ["EVENTS.csv"])
    roots, leaves = geo.readback(root, pins, *V535, ["ROOTS.csv", "LEAVES.csv"])

    def terminal(lst):
        return [s for s in lst if s["event"] == END]

    scope, = terminal(events)
    entry, = terminal(ev)
    check(entry["key"] == scope["key"] and entry["secondary"] == scope["counter_scene"] == "uwa" and
          scope["sounds"] == scope["controls"] == scope["first"] == "0" and scope["scene_count"] == "2"
          and scope["scene_end_exclusive"] == "240", "counter identity or sound context")
    roles = geo.keyed(terminal(cuts), "scene")
    layers, roots, leaves = map(terminal, (layers, roots, leaves))
    summaries = []
    for scene in terminal(scenes):
        index = scene["scene_index"]
        cut = roles[scene["scene"]]
        group = [s for s in roots if s["scene_index"] == index]
        actual = states(scene)
        check(scene["offset"] == cut["cut_offset"] == "0" and cut["sha256"] == scene["sha256"]
              and scene["frames"] == cut["cut_frames"] and not scene["callbacks"] and
              len(group) == len(actual) == int(scene["layer_count"]) and
              {s["layer"]: s["state"] for s in group} == actual and
              all(s["cut_sha256"] == cut["sha256"] for s in group) and
              actual["5"] == actual["35"] == "EMPTY_ROOT", "scope or slot drift")
        summaries.append(dict(index=index, scene=scene["scene"], ticks=scene["frames"], role=cut["role"],
                              cut_sha256=cut["sha256"], picture=actual["5"], caption=actual["35"],
                              counter=actual.get("27", ""), observed=False, sound_stop_known=False))
    check([(t["role"], t["ticks"], t["counter"]) for t in summaries] ==
          [("primary", "100", ""), ("secondary", "240", "COUNTER")], "timelines are not sequential")
    digit, = [s for s in roots if s["layer"] == "27"]
    check(digit["viewport"] == "1280x1024" and len(leaves) == int(digit["children"]) == 7
          and all(z["scene_index"] == "1" and z["layer"] == "27" and
                  (z["first"], z["last"]) == ("0", "239") for z in leaves)
          and sorted(z["name"] for z in leaves if z["dynamic"] == "True") ==
          sorted(z.split(":")[0] for z in entry["overlays"].split(";")), "dynamic slot mismatch")
    check(all((z["width"], z["height"], z["role"], z["scene"]) == ("512", "416", "secondary", "uwa")
              for z in layers) and
          [(z["identity"], int(z["first"]), int(z["end"]), z["blend"]) for z in layers] ==
          [("patch:1951", 0, 240, "0"), ("patch:1961", 0, 120, "2"), ("patch:1962", 120, 240, "2")],
          "changed secondary dimensions or intervals")
    prior = geo.keyed([s for s in scenes if s["family"] == "ac7205" and s["event"] != END], "event")
    return entry, prior, summaries, leaves, layers


def compare(series, row, control, predecessor):
    def keyed(i):
        result = {}
        for t in series:
            if t["row"] == i:
                key = t["position"], t["event"], t["request"]
                check(key not in result, "duplicate placement")
                result[key] = t
        return result

    full, other = keyed(row), keyed(control)
    check(full and full.keys() == other.keys(), "missing cue")
    for key, t in full.items():
        u = other[key]
        direct = t["event"] == predecessor
        check(u | dict(row=row, successor=END if direct else u["successor"]) == t and
              ((not u["successor"]) == direct), "not an exact prefix match")
        yield t | dict(control=control, terminal_edge=direct, control_successor=u["successor"],
                       stop_confirmed=False, apply=False)


def build(root):
    pins = {}
    routes, = geo.readback(root, pins, *previous.V365, ["ROUTES.csv"])
    refs, excluded = geo.readback(root, pins, previous.OUT, V562, ["REFERENCES.csv", "EXCLUDED.csv"])
    visits, = geo.readback(root, pins, *V537, ["VISITS.csv"])
    scope, priors, scenes, leaves, layers = structure(root, pins)
    selectors = geo.keyed([z for z in visits if z["event"] == END], "row")
    check({f"{k}:6" for k in selectors} == set(scope["routes"].split("|")), "lost selector")
    paired, records, direct = [], [], []
    for row in routes:
        if row["terminal_deferred"] == "False":
            continue
        i = row["row"]
        control, e = endpoint(routes, row, selectors.pop(i))
        check(not any(z["row"] in (i, control) for z in excluded), "excluded music on terminal prefix")
        positions = list(compare(refs, i, control, e))
        at_edge = [z for z in positions if z["terminal_edge"]]
        screen = states(priors[e])
        frame = priors[e]["frames"]
        check(screen["5"] == "OTHER_ROOT" and
              screen["35"] == ("OTHER_ROOT" if any(z["bus"] == "VOICE" for z in at_edge) else "EMPTY_ROOT")
              and at_edge and all(z["cut_frames"] == frame for z in at_edge), "mismatched parent")
        paired.append(dict(row=i, control=control, predecessor=e, prefix=row["retained"], positions=len(positions),
                           adjacent=len(at_edge), parent_frames=frame, picture=screen["5"], caption=screen["35"],
                           active="|".join(z["request"] for z in at_edge if z["kind"] == "ACTIVE"),
                           over_samples=max(int(z["outside"]) for z in at_edge),
                           caption_over=max(int(z["caption_over"]) for z in at_edge), handoff_observed=False))
        records.extend(positions)
        direct.extend(at_edge)
    counts = Counter(t["kind"] for t in direct)
    risk = Counter(t["request"] for t in direct if t["kind"] == "ACTIVE")
    check(not selectors and len(paired) == len({t["control"] for t in paired}) == 40 and
          len({t["predecessor"] for t in paired}) == 15 and len(records) == 184 and len(direct) == 100
          and counts == {"INSIDE": 88, "ZERO": 2, "ACTIVE": 10} and risk == {"8310": 8, "10389": 2},
          "terminal set drift")
    summary = dict(group=1, adjacency=dict(counts), pairs=len(paired), prefix_positions=len(records),
                   adjacent_positions=len(direct), active_requests=risk, all_prefix_active=sum(
                       t["kind"] == "ACTIVE" for t in records), predecessor_count=15, terminal=END,
                   native_layers="512x416", dynamic_slots=5, terminal_change_observed=False,
                   render_allowed=False, human_approved=False, upload=False, still_held=True,
                   scope="Only if entered. Empty 5/35 roots do not prove an audio stop or a handoff time. "
                         "The secondary clock is not appended to the primary. Do not mix 512 and 416.")
    return stages.policy.outputs(summary, pins, PAIRS=paired, PREFIX=records, ADJACENT=direct, SCENES=scenes,
                                 LEAVES=leaves, LAYERS=layers)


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
