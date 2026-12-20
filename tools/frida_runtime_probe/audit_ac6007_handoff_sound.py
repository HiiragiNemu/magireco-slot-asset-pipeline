"""Bound the held ac6007 sound transitions without asserting an observed player clock."""
import argparse
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np

from . import audit_native416_event_commands as commands
from . import repair_native416_held_audio_eos as audio
from .audit_final_media_history import check, sha

geo, fam, prev, SPF = audio.geo, audio.fam, audio.prev, audio.SPF
OUT = "ac6007_handoff_sound_v479_20261216"
V454 = "5156303F0E376DAC6004535C5156B150E7D412CFB1EFC68481D910CF4EC27286"
V478 = "D0EFD31248266A296E0A52228EB8F3BFD5D8B89922AE06E90FE6C58FB11A7C18"
BLOCK = 480
LIMIT = 10**(-48/20)


def route_edges(events, routes):
    """Use only selector neighbors. Neither chapter adjacency nor selector adjacency proves playback."""
    visits, edges = defaultdict(list), []
    for z in routes:
        path, selectors = z["path"].split("|"), json.loads(z["selectors"])
        check(z["exact_native_session"] == "False" and len(set(path)) == len(path), "route identity")
        for e, sel in zip(path, selectors, strict=True):
            visits[e].append(f"174:{z['route']}:{sel}")
        edges.extend((z["route"], a, b) for a, b in zip(path, path[1:]))
    check(dict(visits) == {e: z["selector_visits"].split("|") for e, z in events.items()},
          "selector mismatch")
    return edges


def entry_targets(slot, ops):
    stops, starts = [], []
    for z in ops:
        if int(z["delay_ms"]) or str(slot) not in z["nominal_slots_1"].split("|"):
            continue
        if z["operation"] in ("STOP_MASK", "STOP_CHANNEL"):
            stops.append(z["request"])
        elif z["operation"] == "PLAY":
            starts.append(z["ref20"])
    return "|".join(stops), "|".join(starts)


def check_child(item, event):
    keys = [(n, k) for s in event["scenes"] for cut in s["cuts"] for n in cut["z2d_nodes"]
            if n["z2d_node"] == item["z2d_name"]+".z2d" for k in n["motion_keys"]]
    check(len(keys) == 1, "ambiguous parent")
    n, key = keys[0]
    f = key["event_global_start_frame"]
    check(n["event_id"] == item["event"] and f == item["start_frame"] and
          f == n["cut_instance_offset_frames"]+key["local_start_frame"] and
          0 <= f < event["presentation_frame_count"] and round(f*1000/30) == item["start_ms"] and
          item["timing_evidence"] == "static_parent_gfd_z2d_event_global_start_plus_exact_child_callback_frame_0",
          "unbound child clock")
    return f*SPF


def bind_ops(root, pins, events, operations, authority, pictures):
    _, slots, requests, labels = commands.tables(root, pins)
    plays, by_event = {}, defaultdict(list)
    for z in operations:
        e, q, i = z["event"], int(z["request"]), int(z["command_index"])
        decoded = commands.decode_operation(requests[q][i], q)
        check(all(str(v) == z[k] for k, v in decoded.items()) and events[e]["event_info"] == z["event_info"]
              and events[e]["requests"].split(";")[int(z["sound_order"])] == z["request"], "command drift")
        if z["operation"] == "PLAY":
            key = e, int(z["ref20"])
            check(key not in plays, "nonunique event leaf")
            plays[key] = z
        by_event[e].append(z)
    result = {}
    for item in authority:
        e, q, sid = item["event"], item["request_id"], item["sound_id"]
        key, bus = (e, q), item["volume_bus"]
        check(key not in result and labels[q] == item["code_name"], "cue identity")
        if item["source_kind"] == "event_audio_component":
            z = plays.pop(key)
            parent, delay = int(z["request"]), int(z["delay_ms"])
            check(z["bus"] == bus and z["ogg"] == item["ogg_name"] and int(z["sound_id"]) == sid
                  and item["start_ms"] == delay and item["start_frame"] is None, "event cue drift")
            start = delay*48
        else:
            check(item["source_kind"] == "z2d_req_sound" and len(requests[q]) == 1, "unknown origin")
            start = check_child(item, pictures[e])
            parent, delay = q, 0
        slot = commands.channels.validate_leaf(requests, slots, parent, q, delay, sid)
        check((bus == "BGM") == (q == 225 and slot == 50 and sid == 550) and
              item["strict_no_bgm_disposition"] == ("EXCLUDE_AS_BGM_BUS" if bus == "BGM"
                                                     else "RETAIN_VERIFIED_"+bus), "bus mismatch")
        result[key] = dict(event=e, request=q, parent=parent, sound=sid, bus=bus, slot=slot,
                           origin=item["source_kind"], node=item["z2d_name"], local_sample=start,
                           source=item["ogg_path"], bgm_excluded=bus == "BGM")
    check(not plays and len(result) == 42 and Counter(z["bus"] for z in result.values()) ==
          {"SE": 19, "VOICE": 20, "BGM": 3}, "authority coverage")
    return result, by_event


def replay(pins, cuts, plan, calls, aliases, recordings, mix):
    cache, working, actual = {}, [], set()
    buf = np.zeros((int(mix["frames"])*SPF, 2), "<f4")
    for z in calls:
        key = z["event"], int(z["request"])
        r, digest = plan[key], z["sha256"]
        src, a, b = recordings[digest], int(z["start"]), int(z["end"])
        check(key not in actual and not r["bgm_excluded"] and r["bus"] == z["bus"] and
              r["sound"] == int(z["sound"]) and Path(src["path"]) == Path(r["source"]), "cue mismatch")
        actual.add(key)
        if digest not in cache:
            path = Path(src["path"])
            wave = audio.ogg.exact(path, digest, int(src["eos"]))
            check(sha(wave) == src["pcm_sha256"], "decoded PCM changed")
            pins[str(path)] = digest
            cache[digest] = wave
        if z["alias"]:
            alias = aliases[key[0]]
            dest = z["alias"], key[1]
            check(dest == (alias["canonical"], int(alias["common_request"])) and
                  plan[dest]["source"] == r["source"] and z["action"] == "ALIAS_NO_REPLAY" and
                  int(alias["source_first"])*SPF-r["local_sample"] == int(alias["phase_samples"]) ==
                  int(alias["canonical_first"])*SPF-plan[dest]["local_sample"], "alias phase drift")
            continue
        check(a == int(cuts[key[0]]["start_frame"])*SPF+r["local_sample"] and
              0 <= a < b <= len(buf) and b-a <= len(cache[digest]), "placement drift")
        wave = cache[digest]
        check(not np.any(wave[b-a:]), "source truncation")
        buf[a:b] += wave[:b-a]
        working.append(dict(**r, start=a, end=b, wave=wave))
    buf *= float(mix["gain"])
    check(actual == {k for k, v in plan.items() if not v["bgm_excluded"]} and
          len(working) == 37 and sha(buf) == mix["corrected_pcm"], "v478 replay mismatch")
    return working


def edge_rows(edges, cuts, operations, working):
    """Natural tails relative to a hypothetical immediate successor on the parent end."""
    out = []
    for route, a, b in edges:
        frames = int(cuts[a]["parent_frames"])
        for z in working:
            if z["event"] != a:
                continue
            offset = frames*SPF-z["local_sample"]
            check(offset > 0, "source starts outside parent")
            tail = z["wave"][offset:]
            stop, start = entry_targets(z["slot"], operations[b])
            out.append(dict(route=route, before=a, after=b, request=z["request"], slot=z["slot"],
                            boundary_if_immediate=frames, tail=len(tail),
                            nonzero=int(np.any(tail != 0, axis=1).sum()), peak=float(np.abs(tail).max(initial=0)),
                            entry_stop=stop, entry_play_same_slot=start, player_clock_observed=False))
    return out


def magnitude(x):
    rms = np.sqrt(np.mean(np.square(x, dtype=np.float64)))
    return round(20*np.log10(rms), 3) if rms else "-inf"


def overlap(a, b):
    lo, hi = max(a["start"], b["start"]), min(a["end"], b["end"])
    if lo >= hi:
        return None
    x, y = [z["wave"][lo-z["start"]:hi-z["start"]] for z in (a, b)]
    frames = (hi-lo)//BLOCK
    both = np.ones(frames, bool)
    for wave in (x, y):
        samples = wave[:frames*BLOCK].reshape(frames, BLOCK, 2)
        both &= np.mean(np.square(samples, dtype=np.float64), axis=(1, 2)) >= LIMIT**2
    return dict(event=a["event"], other_event=b["event"], a=a["request"], b=b["request"],
                voices=a["bus"] == b["bus"] == "VOICE", slot_a=a["slot"], slot_b=b["slot"],
                lo=lo, hi=hi, samples=hi-lo, rms_a_dbfs=magnitude(x), rms_b_dbfs=magnitude(y),
                peak_a=float(np.max(np.abs(x))), peak_b=float(np.max(np.abs(y))),
                blocks=frames, both_above=both.sum().item(), remainder=hi-lo-frames*BLOCK)


def build(root):
    pins = {}
    calls, records, mixes = geo.readback(root, pins, audio.OUT, V478,
                                          ["CALLS.csv", "RECORDINGS.csv", "MIXES.csv"])
    cuts, routes, refs, aliases = geo.readback(root, pins, prev.control_folder(24), prev.CONTROLS[24][2],
                                               ["CUTS.csv", "ROUTES.csv", "INPUTS.json", "WIN_ALIASES.csv"])
    events, ops = geo.readback(root, pins, commands.OUT, V454, ["EVENTS.csv", "COMMANDS.csv"])

    def bound(name):
        p, = [Path(s) for s in refs if Path(s).name == name]
        check(p.resolve().is_relative_to(root), "control authority outside root")
        return geo.pinned(pins, p, refs[str(p)])

    pics = geo.keyed(bound("AC6007_GFDIRECTION_PRESENTATION_AUTHORITY.json")["events"], "event_id")
    authority = bound("AC6007_EVENT_AUDIO_AUTHORITY.json")["audio_rows"]
    operations = [z for z in ops if z["family"] == "ac6007"]
    events = geo.keyed([z for z in events if z["family"] == "ac6007"], "event")
    cuts = geo.keyed(cuts, "event")
    check(len(cuts) == 10 and pics.keys() == events.keys() == cuts.keys() and all(
        pics[e]["presentation_frame_count"] == int(cuts[e]["parent_frames"]) and
        events[e]["status"] == "HOLD" and events[e]["schedule_proven"] == "False" for e in events),
        "event scope or status changed")
    edges = route_edges(events, routes)
    plan, grouped = bind_ops(root, pins, events, operations, authority, pics)
    mix, = [z for z in mixes if z["group"] == "24"]
    working = replay(pins, cuts, plan, [z for z in calls if z["group"] == "24"],
                     geo.keyed(aliases, "event"), geo.keyed(records, "sha256"), mix)
    transitions = edge_rows(edges, cuts, grouped, working)
    pairs = [p for a, b in combinations(working, 2) if (p := overlap(a, b))]
    controls = [z for z in operations if z["operation"] != "PLAY"]
    intro = [z for z in transitions if z["request"] == 1034]
    check(len(intro) == 4 and len(edges) == 13 and len(routes) == 5 and all(
        z["entry_stop"] == "65" and z["slot"] == 6 and z["boundary_if_immediate"] == 227 and
        z["tail"] == 116801 and grouped[z["after"]][0]["request"] == "65" for z in intro),
        "entry stop changed")
    check(Counter(z["operation"] for z in controls) == {"STOP_CHANNEL": 2, "STOP_MASK": 4, "OP4": 1}
          and len(pairs) == 44 and sum(p["voices"] for p in pairs) == 7, "control or overlap drift")
    summary = dict(group=24, family="ac6007", routes=len(routes), selector_edges=len(edges),
                   sources=len(plan), event_plays=18, child_callbacks=24, stop_operations=6, unknown_ops=1,
                   excluded_bgm=3, aliases=2, mixed=len(working), overlap_pairs=len(pairs), voice_pairs=7,
                   intro_stop_candidate="req65 targets req1034 slot 6 on both branch entries",
                   control_pcm=mix["corrected_pcm"], player_clock_observed=False, render_allowed=False,
                   human_approved=False, upload=False,
                   scope="EDGES: hypothetical next event at parent length, not an observed stop or replacement. "
                         "PAIRS: internal v478 placements, ungained stereo source RMS, complete 10 ms blocks "
                         "from intersection start >= -48 dBFS, not audibility. OP4 remains unknown.")
    return fam.stages.policy.outputs(summary, pins, LEAVES=list(plan.values()), CONTROLS=controls,
                                     EDGES=transitions, PAIRS=pairs)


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
