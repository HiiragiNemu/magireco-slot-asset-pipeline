"""Identify the two 416 intertitles by both picture planes and their actual secondary hosts."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from . import audit_native416_contiguous_planes as planes
from .audit_final_media_history import check, sha

geo, fam, stage, grid = planes.geo, planes.fam, planes.stage, planes.grid
edl, SPF = grid.edl, grid.SPF
OUT = "ac8000_transition_contexts_v607_20261217"
V606 = (planes.OUT, "31D590160FF139A42D29D9117455110B0164226E422B70A6973CEAB153774032")
V321 = ("native416_secondary_audio_v321_20261213",
        "5FBC046058A313D267B878C72410B61BA574B56845E70E6628B983A625165C95")
V322 = ("native416_quarantine_recheck_v322_20261213",
        "1E8F073E7AAF9E57AED5AA0FCEE48066A7D4567F03BDDC9B42E04993EA5F0612")
COMPONENTS = {"ac8000_002": ("patch:1711", "patch:1712"), "ac8000_003": ("patch:1717", "patch:1718")}


def exposures(first, stop, parent_frames, layers):
    """Count coverage of the authored interval only, without assuming LP, hold or scene extension."""
    check(0 <= first < stop and parent_frames > 0, "span")
    active = [0]*(stop-first)
    for x in layers:
        if not x["identity"] or (x["width"], x["height"]) != ("416", "232"):
            continue
        a, b = int(x["first"]), int(x["end"])
        check(0 <= a < b, "invalid primary")
        for t in range(max(first, a), min(stop, b, parent_frames)):
            active[t-first] += 1
    in_cut = max(0, min(stop, parent_frames)-first)
    return dict(in_primary=in_cut, past_primary=stop-first-in_cut,
                no_direct_416=active[:in_cut].count(0), direct_416=active[:in_cut].count(1),
                multiple_416=sum(n > 1 for n in active[:in_cut]))


def verify_marker(cut, host, layers, sources):
    name, first, n = cut["cut"], int(cut["cut_offset"]), int(cut["cut_frames"])
    a, b = sorted(layers, key=lambda x: int(x["first"]))
    check((a["identity"], b["identity"]) == COMPONENTS[name] and
          host["loop"] == "60" and int(host["frames"]) == n and
          host["cut_offset"] == host["start"] == cut["cut_offset"] and
          host["status"] == "STRUCTURAL_KEY" and host["layout_delta"] == "0" and host["calls"] == "1"
          and json.loads(host["flags"]) == [0, 3, 1] and json.loads(host["fields"]) == [0, n-1]*3+[-1],
          "secondary clock")
    for x, left, right in ((a, 0, 60), (b, 60, n)):
        z = sources[x["identity"]]
        check(z["opaque"] == "0" and 0 < int(z["max_coverage"]) < 416*232
              and x["source"] == x["authored"] == z["name"] and x["host"] == host["host"]
              and x["role"] == host["role"] == cut["role"] and x["blend"] == "0" and x["opacity"] == "1.0"
              and json.loads(x["xy"]) == [512, 288] and (x["width"], x["height"]) == ("416", "232")
              and x["layout_frames"] == x["source_frames"] == z["frames"] == str(right-left)
              and (int(x["first"]), int(x["end"])) == (left+first, right+first), "marker layer")
    return first+int(sources[a["identity"]]["first_visible"]), first+n


def selection(root, pins):
    categories, patterns = geo.readback(root, pins, *edl.bank.previous.V520R, ["CATEGORIES.csv", "PATTERNS.csv"])
    selectors, = geo.readback(root, pins, *edl.V493, ["SELECTORS.csv"])
    category, = edl.select(categories, "family", "ac8000")
    check((category["category"], category["kind"], category["rows"]) == ("10070", "211", "5"), "ac8000")
    seq = geo.keyed(edl.select(selectors, "family", "ac8000"), "row")
    result = []
    for z in edl.select(patterns, "family", "ac8000"):
        key, event = seq[z["row"]]["assignments"].split(":")
        check(z["category"] == "10070" and z["kind"] == "211" and key == "0", "selector")
        result.append(dict(row=z["row"], label=z["label"], event=event,
                           scope="416_TRANSITION_LAYER" if event in COMPONENTS else "DEFER_OTHER_SIZE"))
    check(len(result) == len(seq) == 5, "incomplete selector")
    return result


def build(root):
    pins = {}
    choices = selection(root, pins)
    events, cuts, hosts, layers, secondary = geo.readback(
        root, pins, *stage.clocks.V320, ["EVENTS.csv", "CUTS.csv", "HOSTS.csv", "LAYERS.csv", "SECONDARY.csv"])
    pictures, = geo.readback(root, pins, *V606, ["SOURCES.csv"])
    scope, = geo.readback(root, pins, *edl.bank.cat.V483, ["FAMILY_SCOPE.csv"])
    commands, = geo.readback(root, pins, stage.slot.pairs.matrix.CMD, stage.slot.pairs.matrix.V454, ["EVENTS.csv"])
    old, = geo.readback(root, pins, *V321, ["HOLDS.csv"])
    quarantine, = geo.readback(root, pins, *V322, ["EVENTS.csv"])
    effects, = geo.readback(root, pins, stage.mana.overlap.OUT, stage.mana.V495, ["EFFECTS.csv"])
    bindings, = geo.readback(root, pins, *edl.bank.previous.V459, ["BINDINGS.csv"])
    state = geo.keyed(scope, "family")
    src, sites = geo.keyed(pictures, "identity"), geo.keyed(events, "event")
    command = geo.keyed(commands, "event")
    parent = geo.keyed([z for z in cuts if z["role"] == "primary"], "event")
    layers_by_event = grid.group(layers)
    for option in choices:
        e = option["event"]
        part = layers_by_event[e]
        option["assets"] = "|".join(t["identity"] for t in part)
        option["size"] = "|".join(sorted({t["width"]+"x"+t["height"] for t in part}))
        check(sites[e]["routes"] == option["row"]+":0" and
              (option["size"] == "416x232") == (e in COMPONENTS) and
              option["size"] in ("512x288", "512x416", "416x232"), "scope drift")
    contexts = geo.keyed([z for z in cuts if z["cut"] in COMPONENTS], "event")
    titles = geo.keyed([z for z in hosts if z["cut"] in COMPONENTS], "event")
    se = geo.keyed([z for z in secondary if z["request"] == "947"], "event")
    cues = geo.keyed([z for z in bindings if z["request"] == "947"], "event")
    held = geo.keyed([z for z in old if z["request"] == "947"], "event")
    isolated = geo.keyed([z for z in quarantine if z["secondary_requests"] == "947"], "event")
    pending = geo.keyed([z for z in effects if z["effect"] == "947"], "event")
    check(len(contexts) == 51 and set(titles) == set(contexts) == set(se) | set(COMPONENTS)
          and set(cues) == set(pending) and len(held)+len(isolated)+len(cues) == len(contexts)
          and set(held) | set(isolated) | set(cues) == set(contexts), "unclassified contexts")
    digest, = {z["source_sha256"] for z in cues.values()}
    ref, = [z for z in edl.buffers.clocks(root, pins).values() if z["sha256"] == digest]
    audio = edl.buffers.source(pins, ref)
    check(len(audio) == 44101 and audio.shape[1] == 2 and np.any(audio[-1]), "marker audio")
    results = []
    for e, cut in sorted(contexts.items()):
        host = titles[e]
        component = cut["cut"]
        status = state[cut["family"]]["status"]
        start, length = int(cut["cut_offset"]), int(cut["cut_frames"])
        boundary = int(parent[e]["cut_frames"])
        active = [z for z in layers_by_event[e] if z["cut"] == component]
        first, stop = verify_marker(cut, host, active, src)
        proto = titles[component]
        check(all(host[k] == proto[k] for k in ("sha256", "key_offset", "host", "fields", "flags")),
              "changed host identity")
        event = sites[e]
        visits = event["routes"].split("|")
        check({event["kind"]+":"+v for v in visits} == set(command[e]["selector_visits"].split("|"))
              and not status.startswith("FIRST_WATCH"), "unexpected link or exposure")
        base = [z for z in layers_by_event[e] if z["role"] == "primary" and z["cut"] != component]
        if e in se:
            s = se[e]
            check(s["host"] == host["host"] and s["cut"] == component and s["scene"] == cut["scene"]
                  and s["bus"] == "SE" and s["sound_id"] == "3451" and int(s["frame"]) == start
                  and int(s["sample"]) == start*SPF and cut["role"] == "secondary", "unbound placement")
        else:
            check(e == component and start == 0 and not base, "master is not a blank base")
        if e in held:
            old_row = held[e]
            check(status == "HOLD" and old_row["host"] == host["host"] and
                  old_row["frame"] == str(start) and old_row["sha256"] == digest and
                  old_row["auto_add"] == "False", "held context")
            policy = old_row["state"]
        elif e in isolated:
            previous = isolated[e]
            check(status == "QUARANTINED" and not previous["secondary_in_edit"]
                  and cut["scene"] == previous["secondary"], "quarantined context")
            policy = "OLD_EDIT_NO_SEPARATE_CUE" if previous["in_edit"] == "True" else "OUTSIDE_OLD_EDIT"
        else:
            b = cues[e]
            check(b["bus"] == "SE" and b["slot"] == "5" and b["sound_id"] == "3451"
                  and b["origin"] == cut["role"] and b["nominal"] == b["projected"] == str(start*SPF)
                  and b["host"] == host["host"] and b["length"] == str(len(audio))
                  and pending[e]["effect_sha256"] == digest, "slot clock")
            policy = "TRANSITION_SOURCE_ONLY" if e in COMPONENTS else "PENDING_COMPOSITION"
        results.append(dict(event=e, status=status, policy=policy, visits=len(visits), routes=event["routes"],
                            component=component, role=cut["role"], scene=cut["scene"], source=host["host"],
                            clip_sha256=cut["sha256"], host_sha256=host["sha256"], primary_sha256=parent[e]["sha256"],
                            first=start, first_nonempty=first, loop=start+int(host["loop"]), stop=stop,
                            primary_frames=boundary, mask_length=length,
                            **exposures(first, stop, boundary, base),
                            request=947, request_start=start*SPF, request_end=start*SPF+len(audio),
                            sound_past_primary=max(0, (start-boundary)*SPF+len(audio)), automatic_mix=False,
                            direct_sources="|".join(z["identity"] for z in base if z["width"] == "416"),
                            render_allowed=False))
    linked = [z for z in results if z["role"] == "secondary"]
    check(len(linked) == 49 and sum(t["visits"] for t in linked) == 83 and
          sum(t["policy"] == "OLD_EDIT_NO_SEPARATE_CUE" for t in linked) == 3, "distribution")
    result = dict(definitions=2, deferred=3, embedded_events=len(linked), families=len({t["event"][:6] for t in linked}),
                  selector_uses=sum(t["visits"] for t in linked), contexts=dict(Counter(t["component"] for t in linked)),
                  policies=dict(Counter(t["policy"] for t in linked)), statuses=dict(Counter(t["status"] for t in linked)),
                  no_direct_background=sum(not t["direct_sources"] for t in linked),
                  sound_extends=sum(bool(t["sound_past_primary"]) for t in linked),
                  marker_extends=sum(bool(t["past_primary"]) for t in linked), audio_947=digest, pcm_sha256=sha(audio),
                  media_changed=False, human_approved=False, upload=False, render_allowed=False,
                  scope="Secondary cut references only; first nonempty alpha is not the trigger. No invented backing, "
                        "runtime playout, timeline extension, auto-add, de-duplication, or separate film.")
    return fam.stages.policy.outputs(result, pins, CONTEXTS=results, SELECTION=choices)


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
