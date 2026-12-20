"""Reconcile the pending 416 audio slots. A collision report, not a device mix or trim list."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np

from . import audit_ac5102_audio_scope as audio
from . import audit_native416_dispatch_clock as dispatch
from .audit_final_media_history import check, sha

cmd, geo, base, sel = audio.commands, audio.geo, audio.base, audio.sel
prior = sel.binding.prior
OUT = "native416_pending_slot_clocks_v459_20261216"
V299 = "20405C55AE011B25F194788D472DA9BDF66C9F9A798381DB77DE4FBF3FBEE2AD"
V455 = "91112DBDBBF7E1D997189FCB9C8FE4E9CD1F516AE97C776A6723BE07AEED536C"
INVENTORY = "native416_draw_inventory_v451_20261215"


def event_tick(delay):
    """Equivalent grid only: no assumption about an actual device sample."""
    tick = dispatch.due_tick(delay)
    check(tick == 0 if not delay else (tick-1)*dispatch.STEP_MS < delay <= tick*dispatch.STEP_MS,
          "delay outside due-tick bounds")
    return tick


def bind(site, requests, slots, plays):
    parent = int(site["parent_request"] or site["request"])
    leaf, sid = int(site["request"]), int(site["sound_id"])
    matches = [(i, w) for i, w in enumerate(requests[parent]) if w[2] == 1 and w[20] == leaf]
    check(len(matches) == 1, "ambiguous playback request")
    index, words = matches[0]
    delay = words[3]
    slot = cmd.channels.validate_leaf(requests, slots, parent, leaf, delay, sid)
    check(words[1] == words[4] == words[19] == 0 and words[18] == 2 and words[5] in (1, 5, 8)
          and (words[5] == 5) == (site["bus"] == "VOICE"), "unmodeled flag or priority")
    order, tick, projected = "", None, None
    if site["origin"] == "event":
        key = (site["event"], parent, leaf, delay)
        op = plays.pop(key)
        check(int(op["command_index"]) == index and op["sound_id"] == str(sid) and
              op["bus"] == site["bus"] and op["nominal_slots_1"] == str(slot) and
              site["clock"] == "event_ms" and int(site["start_sample"]) == delay*48, "event request drift")
        order = int(op["sound_order"])
        tick = event_tick(delay)
        projected = 800*tick
    else:
        check(site["origin"] in ("primary", "secondary") and not site["parent_request"] and
              site["host_sha256"] and not delay and not index and len(requests[parent]) == 1, "unresolved host")
        if site["clock"] == "missing":
            check(not site["start_sample"] and not site["end_sample"] and not site["parent_frame"] and
                  site["timing"] == "MISSING_PARENT", "missing frame promoted to zero")
        else:
            check(site["clock"] == {"primary": "parent_frame", "secondary": "scene_global_frame"}[site["origin"]]
                  and site["key_offset"], "unexpected clock")
            projected = int(site["parent_frame"])*1600
            check(projected == int(site["start_sample"]), "different parent origin")
    start = int(site["start_sample"]) if projected is not None else None
    n = int(site["samples"])
    check(n > 0 and (start is None or int(site["end_sample"]) == start+n), "sample span")
    check((site["bus"] == "BGM") == (site["comparison"] == "EXCLUDE_BGM"), "music gate")
    return dict(family=site["family"], event=site["event"], origin=site["origin"], host=site["host"],
                parent=parent, request=leaf, sound_id=sid, bus=site["bus"], slot=slot, order=order,
                command=index, delay=delay, tick=tick, priority=words[4], raw_w5=words[5],
                nominal=start, projected=projected, length=n, source_sha256=site["sha256"],
                parent_frames=int(site["parent_frames"]), timing=site["timing"], comparison=site["comparison"],
                blocked=site["comparison"] in ("BLOCK_DURATION", "EXCLUDE_BGM", "NO_INLINE_KEY"))


def intersections(a, b, key):
    x, y = a[key], b[key]
    check(x is not None and y is not None and a["slot"] == b["slot"] and a["event"] == b["event"],
          "unrelated clocks")
    start = max(x, y)
    end = min(x+a["length"], y+b["length"])
    return start, max(0, end-start)


def schedule(pair, ordered, controls):
    a, b = pair
    start, overlap = intersections(a, b, "projected")
    _, nominal = intersections(a, b, "nominal")
    check(overlap and nominal and a["bus"] == b["bus"] and not a["blocked"] and not b["blocked"],
          "new clock-sensitive edge or incomplete evidence")
    between = [c for c in ordered if a["projected"] < c["projected"] < b["projected"]]
    if a["projected"] == b["projected"]:
        kind = "TIED_PLAY_NO_WINNER"
    elif between:
        kind = "INTERVENING_PLAY"
    elif a["origin"] == b["origin"] == "event" and a["order"] == b["order"]:
        kind = "SAME_ROOT_SEQUENCE"
    elif a["origin"] == b["origin"] == "primary":
        kind = "DISTINCT_PARENT_KEYS"
    else:
        kind = "CROSS_SCENE"
    stops = [(event_tick(int(op["delay_ms"])), op) for op in controls
             if op["operation"] in ("STOP_CHANNEL", "STOP_MASK")
             and str(a["slot"]) in op["nominal_slots_1"].split("|")]
    early = [t for t, op in stops if op["raw_w1"] == "0" and a["projected"] < t*800 < start and
             a["origin"] == "event" and a["order"] == int(op["sound_order"])]
    return dict(kind=kind, nominal_overlap=nominal, projected_begin=start, projected_overlap=overlap,
                intervening="|".join(str(c["request"]) for c in between),
                raw_stops="|".join(f'{op["request"]}@{t}:w1={op["raw_w1"]}' for t, op in stops),
                same_root_prior_stop_tick=min(early) if early else None)


def order_key(x):
    # For ties keep the table order for display only, never use it to pick a winner.
    return x["projected"], x["order"] if x["order"] != "" else -1, x["command"], x["request"]


def candidates(bound, controls):
    grouped = defaultdict(list)
    for x in bound:
        if x["bus"] != "BGM" and x["projected"] is not None:
            grouped[x["event"], x["slot"]].append(x)
    pairs, reordered = [], []
    for (event, slot), group in sorted(grouped.items()):
        seq = sorted(group, key=order_key)
        if len(group) > 1 and all(z["origin"] == "event" for z in group):
            declared = sorted(group, key=lambda x: (x["order"], x["command"]))
            if declared != seq:
                reordered.append(dict(family=seq[0]["family"], event=event, slot=slot,
                                      declared="|".join(str(z["request"]) for z in declared),
                                      due="|".join(str(z["request"]) for z in seq),
                                      ticks="|".join(str(z["tick"]) for z in seq)))
        for a, b in combinations(seq, 2):
            if any(intersections(a, b, k)[1] for k in ("nominal", "projected")):
                pairs.append((a, b, schedule((a, b), seq, controls.get(event, []))))
    return pairs, reordered


def analyze(pairs, clocks, pins):
    cache, rows, sources = {}, [], []
    for a, b, risk in pairs:
        pcm = []
        for z in (a, b):
            digest = z["source_sha256"]
            ref = clocks[digest]
            n = int(ref["eos"])
            check(z["length"] == n, "different EOS")
            if digest not in cache:
                path = Path(ref["path"])
                data = base.ogg.exact(path, digest, n)
                pins[str(path)] = digest
                cache[digest] = data
                sources.append(dict(path=str(path), sha256=digest, pcm_sha256=sha(data), samples=n))
            pcm.append(cache[digest])
        start, length = risk["projected_begin"], risk["projected_overlap"]
        parts = [w[start-x["projected"]:start-x["projected"]+length] for w, x in zip(pcm, (a, b), strict=True)]
        check(all(len(v) == length for v in parts), "short PCM")
        # Hypothetical tail loss if the later request replaces the first. Not a mixing directive.
        ordered = risk["kind"] != "TIED_PLAY_NO_WINNER"
        stop = risk["same_root_prior_stop_tick"]
        point = (stop*800 if stop is not None else start) - a["projected"]
        check(0 <= point < len(pcm[0]), "different overlap")
        energy = np.square(pcm[0], dtype=np.float64).sum(axis=1)
        fraction = float(energy[point:].sum()/energy.sum()) if ordered and energy.sum() else None
        rows.append(dict(family=a["family"], event=a["event"], bus=a["bus"], slot=a["slot"],
                         a_request=a["request"], b_request=b["request"], a_parent=a["parent"], b_parent=b["parent"],
                         a_start=a["projected"], b_start=b["projected"], a_order=a["order"], b_order=b["order"],
                         a_sha256=a["source_sha256"], b_sha256=b["source_sha256"], **risk,
                         **audio.compare(*parts), full_pcm_equal=bool(np.array_equal(*pcm)),
                         first_energy_at_or_after_boundary=fraction if not risk["intervening"] else None,
                         dispatch_proven=False))
    return rows, sources


def build(root):
    pins = {}
    proof = geo.pinned(pins, root/"native416_dispatch_clock_v299_20261212/DISPATCH.json", V299)
    check(proof["proof"]["hz"] == 60 and proof["proof"]["increment_ms"] == dispatch.STEP_MS and
          proof["exact_device_samples"] is None and proof["render_permission"] is False, "dispatch assumptions")
    scope, = geo.readback(root, pins, INVENTORY, cmd.V451, ["PENDING_SCOPE.csv"])
    pending = geo.keyed(scope, "family")
    ev, sites = geo.readback(root, pins, prior.OUT, sel.binding.V445, ["EVENTS.csv", "AUDIO_SITES.csv"])
    indexed, commands = geo.readback(root, pins, cmd.OUT, audio.V454, ["EVENTS.csv", "COMMANDS.csv"])
    earlier, = geo.readback(root, pins, audio.OUT, V455, ["INTERSECTIONS.csv"])
    clocks, = geo.readback(root, pins, base.ogg.OUT, cmd.delivery.guide.story.audit.V436, ["CLOCKS.csv"])

    def current(rows):
        return [x for x in rows if x["family"] in pending]

    table = geo.keyed(current(indexed), "event")
    verified = geo.keyed(current(ev), "event")
    check(len(pending) == 68 and len(table) == 2966 and set(table) == set(verified) and
          all(z["family"] == verified[k]["family"] and z["status"] == pending[z["family"]]["state"]
              and z["status"] in ("AUDIENCE_CODE_AUDIT", "CLASSIFICATION_PENDING")
              for k, z in table.items()), "pending inventory changed")
    ops = current(commands)
    plays = {(x["event"], int(x["request"]), int(x["ref20"]), int(x["delay_ms"])): x
             for x in ops if x["operation"] == "PLAY"}
    check(len(plays) == sum(z["operation"] == "PLAY" for z in ops) == 3042, "ambiguous event PLAY")
    _, slots, requests, _ = cmd.tables(root, pins)
    bound = [bind(z, requests, slots, plays) for z in current(sites)]
    check(not plays and len(bound) == 5417 and
          all(table[z["event"]]["family"] == z["family"] for z in bound), "unbound event or audio")
    pairs, reorders = candidates(bound, sel.grouped(ops))
    result, sources = analyze(pairs, geo.keyed(clocks, "sha256"), pins)
    previous = {(x["event"], x["a_request"], x["b_request"]): (int(x["overlap_samples"]), x["screen"])
                for x in earlier if x["same_slot"] == "True"}
    now = {(x["event"], str(x["a_request"]), str(x["b_request"])): (x["projected_overlap"], x["screen"])
           for x in result if x["family"] == "ac5102"}
    check(len(now) == 22 and now == previous, "changed ac5102 windows")
    counts = Counter(x["family"] for x in table.values())
    by_site, by_pair = (sel.grouped(values, "family") for values in (bound, result))
    families = []
    for k, row in sorted(pending.items()):
        items, matches = by_site[k], by_pair[k]
        check(counts[k] == int(row["events"]), "event denominator")
        families.append(dict(family=k, state=row["state"], events=counts[k], sites=len(items),
                             excluded_bgm=sum(z["bus"] == "BGM" for z in items),
                             missing=sum(z["projected"] is None for z in items),
                             duration_issue=sum(z["comparison"] == "BLOCK_DURATION" for z in items),
                             pairs=len(matches), matched_events=len({z["event"] for z in matches}),
                             both_in_10ms=sum(z["shared_ge_minus48_10ms"] > 0 for z in matches),
                             ties=sum(z["kind"] == "TIED_PLAY_NO_WINNER" for z in matches),
                             intervening=sum(bool(z["intervening"]) for z in matches),
                             new_group_count="UNDETERMINED", render_allowed=False))
    blockers = [x for x in bound if x["blocked"] and x["bus"] != "BGM"]
    check(len(result) == 279 and len(sources) == 83 and len(blockers) == 4, "collision set changed")
    summary = dict(series=len(scope), events=len(table), placements=len(bound), excluded_bgm=sum(
        x["bus"] == "BGM" for x in bound), delayed_non_music=sum(
        x["bus"] != "BGM" and x["delay"] > 0 for x in bound), table_order_different=len(reorders),
        same_slot_pairs=len(result), affected_families=len({x["family"] for x in result}),
        affected_events=len({x["event"] for x in result}), distinct_ogg=len(sources),
        missing_parent=sum(x["projected"] is None for x in bound), blocked_duration=sum(x["comparison"] == "BLOCK_DURATION" for x in blockers),
        kind=Counter(x["kind"] for x in result), by_bus=Counter(x["bus"] for x in result),
        same_root_prior_stop=sum(x["same_root_prior_stop_tick"] is not None for x in result),
        overlap_delta=sum(x["projected_overlap"] != x["nominal_overlap"] for x in result),
        shared_10ms=Counter(x["bus"] for x in result if x["shared_ge_minus48_10ms"]),
        screen=Counter(x["screen"] for x in result), identical_full_pcm=sum(x["full_pcm_equal"] for x in result),
        scope="Within known event starts only. Normal uninterrupted 60Hz delay bounds; callback frames on parent "
              "grid. Not proof of same-pass consumption, active voice replacement, exit or device samples.",
        render_allowed=False, upload=False, human_approved=False)
    return base.policy.outputs(summary, pins, FAMILIES=families, BINDINGS=bound, BLOCKED_SITES=blockers,
                               COLLISIONS=result, REORDERED=reorders, SOURCES=sources)


def run(root, mode):
    docs = build(root)
    cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
