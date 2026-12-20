"""ac5102: constrain edit lengths by all recorded dialogue and SE, not just speech.

A projection assumes the given columns *are* visited. It is not a trace,
does not schedule old callbacks again and cannot admit a chapter to review.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from . import audit_ac5102_listening_ledger as text
from . import audit_ac5102_stage_overlaps as stage
from .audit_final_media_history import check, sha

geo, fam, audio = text.geo, text.fam, text.audio
OUT = "ac5102_voice_boundaries_v516_20261216"
V515 = "A7E7ABC7D1025073F163EC0F6C8866F9301ABF061CCA35B039C55C10B455DDE8"
V463 = "C4D8ADFBBF5366F5F00B58C62CA81F84FEF2D6370FD62CF29436F72C2C4D69F9"
V506 = "17468D84D459F79E9B281C24703A97545A9E96E8D11675B191B77BAEE07C0938"
V445 = "B0562C20429E07EBEE1E5232A5F167D3747352621FB0214CE201939D9F03E1BE"
V512 = "27CEE83D67E34E46463B7728F05DC664AB6541B7AB9E9C44807FD3C838968321"
S = 1600


def load_wave(ref, pins):
    path = Path(ref["path"])
    wave = text.coverage.ogg.exact(path, ref["sha256"], int(ref["samples"]))
    check(sha(wave) == ref["pcm_sha256"], "decoded source changed")
    pins[str(path)] = ref["sha256"]
    return wave


def loss(wave, prefix):
    check(0 < prefix <= len(wave) and np.isfinite(wave).all(), "outside voice")
    tail = wave[prefix:]
    energy = float(np.sum(np.square(wave, dtype=np.float64)))
    check(energy > 0, "silent recording")
    n = len(tail)//480
    power = np.square(tail[:480*n], dtype=np.float64).reshape(n, 480, 2).mean(axis=(1, 2))
    return dict(missing=len(tail), peak=float(np.max(abs(tail), initial=0)),
                energy=float(np.sum(np.square(tail, dtype=np.float64)))/energy,
                loud_10ms=int(np.count_nonzero(power >= audio.RMS**2)))


def bound(parent, period, endpoints):
    """Minimum conditional exit, either arbitrary frame or complete visual cycles."""
    check(0 < period <= parent and endpoints and min(endpoints) > 0, "invalid loop")
    extra = max(0, max(endpoints)-parent*S)
    frames = (extra+S-1)//S
    cycles = (frames+period-1)//period
    return frames, cycles, parent+cycles*period


def voice_cases(sites, placements, refs, best, pins):
    actual = text.gaps.index(sites, "event", "request")
    check(set(actual) == {(x["event"], x["request"]) for x in placements if x["bus"] == "VOICE"},
          "incomplete voice index")
    out = []
    waves = {}
    for z in placements:
        if z["bus"] != "VOICE":
            continue
        name, q = z["event"], z["request"]
        s = actual[name, q]
        first, end, parent = (int(s[k]) for k in ("first", "eos", "parent"))
        check((first, end-first, parent) == tuple(int(z[k]) for k in ("start", "samples", "parent_end")) and
              s["source_sha256"] == z["source_sha256"] == refs[q]["sha256"], "site timing drift")
        later = sorted((int(v["first"]), v["request"]) for (ev, _), v in actual.items()
                       if ev == name and v["slot"] == s["slot"] and int(v["first"]) > first)
        stop, other = later[0] if later and later[0][0] < min(end, parent) else (min(parent, end), "")
        check(stop-first == int(z["prefix_under_test"]), "changed cut")
        if stop == end:
            continue
        check(s["role"] == "BODY" and s["slot"] == "8" and
              z["condition"] == ("LATER_PLAY" if other else "PARENT_END"), "different voice policy")
        if q not in waves:
            waves[q] = load_wave(refs[q], pins)
        prefix = int(best[q]["best_prefix"])
        out.append(dict(event=name, request=q, first=first, eos=end, parent=parent, test_stop=stop,
                        next_request=other, reason=z["condition"], **loss(waves[q], stop-first),
                        best_prefix_elsewhere_or_here=prefix, full_elsewhere=prefix == len(waves[q]),
                        device_stop=None, apply=False))
    return out, waves


def picture(prep, layers, nodes, sources):
    node, = nodes[prep]
    parent, loop = int(node["parent_frames"]), int(node["loop"])
    check(node["role"] == "NATIVE_BODY" and node["slot"] == "5" and node["start"] == "0" and
          node["end_exclusive"] == str(parent) and json.loads(node["flags"]) == [0, 3, 1] and
          node["slot_activation_observed"] == "False", "unknown preparation")
    ticks = stage.expand(layers[prep], parent, "NATIVE_BODY", sources)
    intro, repeat = ticks[0][0], ticks[loop][0]
    check(0 < loop < parent and intro != repeat and len(layers[prep]) == 2 and
          ticks == [(intro, k) for k in range(loop)]+[(repeat, k) for k in range(parent-loop)],
          "not a single prefix plus loop")
    return parent, parent-loop, repeat


def stop_slots(stop):
    slots = [k+1 for k in range(64) if int(stop["mask"], 16) & (1 << k)]
    expected = {"72": list(range(3, 11))+[33], "73": list(range(4, 11))+[33]}
    check(stop["operation"] == "STOP_MASK" and slots == expected.get(stop["parent"]) and
          "|".join(map(str, slots)) == stop["slots"], "wrong stop mask")
    return slots


def row_bounds(pair, row, stop, parent, period, layer, prep, action, refs, prior, waves):
    name, nxt = pair["preparation"], pair["compact"]
    check((row["col_2"], row["col_4"], row["active_3"], row["active_4"]) == (name, nxt, name, nxt)
          and row["ticks_between"] == "UNKNOWN" and row["col_7"] == stop["event"], "row or stop changed")
    slots = stop_slots(stop)
    voice, = [x for x in prep if x["bus"] == "VOICE"]
    check(voice["slot"] == "8" and all(x["column"] == "2" and int(x["parent_end"]) == parent*S
          and x["slot"] in ("3", "4", "5", "8") for x in prep), "different origin")
    action_voice = [z for z in action if z["slot"] == "8"]
    check(len(action_voice) <= 1 and all(z["column"] == "4" for z in action), "unknown next slot")
    check(not any(z["slot"] in ("4", "5") for z in action), "new cross-boundary conflict")
    endpoints = []
    for z in prep:
        q = z["request"]
        ref = refs[q]
        check(z["source_sha256"] == ref["sha256"] and z["samples"] == ref["samples"] and
              z["slot"] == ref["slot"], "track drift")
        rivals = [x for x in action if x["slot"] == z["slot"]]
        start = int(z["start"])
        first = min((int(x["start"]) for x in rivals), default=None)
        eos = start+int(z["samples"])
        endpoints.append(dict(row=row["row"], preparation=name, action=nxt, request=q, slot=z["slot"],
                              bus=z["bus"], eos=eos, last_signal=start+int(ref["last_above_floor"])+1,
                              next_first=first, competitors="|".join(x["request"] for x in rivals),
                              already_tied=z["condition"] == "TIE_UNRESOLVED",
                              samples_missing_at_first_cut=max(0, eos-parent*S),
                              samples_missing_at_handoff=0 if first is None else max(0, eos-parent*S-first),
                              scheduling_proven=False))
    spoken, = [z for z in endpoints if z["bus"] == "VOICE"]
    q = spoken["request"]
    first = spoken["next_first"]
    past = max(0, spoken["eos"]-parent*S)
    check(bool(past) == bool(prior), "voice scope changed")
    if prior:
        check(prior["actual_exit"] == "NOT_OBSERVED" and int(prior["past"]) == past and
              prior["next_request"] == spoken["competitors"] and prior["request"] == q and
              int(prior["period"]) == period and prior["action"] == nxt, "v463 disagreement")
    missing = spoken["samples_missing_at_handoff"]
    risk = loss(waves[q], len(waves[q])-missing) if missing else None
    tests = {
        "voice": [spoken["eos"]],
        "handoff": [z["eos"]-z["next_first"] for z in endpoints if z["next_first"] is not None],
        "signal": [z["last_signal"] for z in endpoints],
        "all": [z["eos"] for z in endpoints],
    }
    limits = {}
    for scope, ends in tests.items():
        frames, cycles, exit_frame = bound(parent, period, ends)
        limits.update({scope+"_extra": frames, scope+"_cycles": cycles, scope+"_exit": exit_frame})
    if prior:
        check(limits["voice_cycles"] == int(prior["extra_whole_cycles_to_eos"]), "voice bound changed")
    # Earlier signal detection does not permit trimming the remaining samples.
    check(limits["all_exit"] >= max(limits["voice_exit"], limits["handoff_exit"], limits["signal_exit"]),
          "inconsistent bounds")
    unresolved = any(z["already_tied"] for z in endpoints) or any(
        z["condition"] == "TIE_UNRESOLVED" for z in action)
    return dict(row=row["row"], speaker=pair["speaker"], button=pair["button"], preparation=name, action=nxt,
                voice=q, next_voice=spoken["competitors"], parent_frames=parent, loop_source=layer,
                period=period, past=past, missing_at_next_voice=missing, loss_fraction=risk["energy"] if risk else None,
                last_voice_sample=spoken["last_signal"]-1, **limits,
                full_constraint="|".join(z["request"] for z in endpoints if z["eos"] == max(tests["all"])),
                same_tick_pending=unresolved, later_stop=stop["event"], stop_request=stop["parent"],
                stop_slots=stop["slots"], stop_includes_3=3 in slots, actual_exit=None, edit_selected=False), endpoints


def build(root):
    pins = {}
    sites, = geo.readback(root, pins, text.OUT, V515, ["SITES.csv"])
    sources, = geo.readback(root, pins, audio.OUT, text.gaps.V455, ["SOURCES.csv"])
    refs = geo.keyed(sources, "request")
    placements, = geo.readback(root, pins, stage.prev.OUT, stage.V461, ["PLACEMENTS.csv"])
    expectations, = geo.readback(root, pins, text.coverage.OUT, V512, ["REQUESTS.csv"])
    baseline = geo.keyed([z for z in expectations if z["rule"] == "UNRESOLVED"], "identity")
    cuts, waves = voice_cases(sites, placements, refs, baseline, pins)
    target = {z["request"] for z in cuts if not z["full_elsewhere"]}
    check(target == {"7840", "3581", "7064"} and len(cuts) == 18, "different voice gaps")
    all_clocks, = geo.readback(root, pins, text.coverage.ogg.OUT, audio.commands.delivery.guide.story.audit.V436,
                               ["CLOCKS.csv"])
    pool, = geo.readback(root, pins, "native416_pending_sound_clocks_v445_20261215", V445, ["AUDIO_SITES.csv"])
    unavailable = []
    for q in sorted(target):
        ref = refs[q]
        others = [x for x in pool if x["request"] == q or x["sha256"] == ref["sha256"]]
        same_size, = [x for x in all_clocks if x["eos"] == ref["samples"]]
        check(same_size["sha256"] == ref["sha256"] and len(others) == int(ref["sites"]) and
              all(z["family"] == "ac5102" and z["request"] == q for z in others), "look for alternative site")
        b = baseline[q]
        unavailable.append(dict(request=q, sites=len(others), best_sites=b["best_sites"], best=int(b["best_prefix"]),
                                **loss(waves[q], int(b["best_prefix"])), same_length_in_bank=1,
                                other_bound_family=None, transfer=False))
    pairs, prior = geo.readback(root, pins, stage.OUT, V463, ["PAIRS.csv", "PREPARATION.csv"])
    raw, = geo.readback(root, pins, stage.stages.OUT, stage.V462, ["GRID.csv"])
    grid = geo.keyed([x for x in raw if x["family"] == "ac5102"], "row")
    masks, = geo.readback(root, pins, "native416_fade_dispatch_v506_20261216", V506, ["STOP_HIGH.csv"])
    stops = geo.keyed([x for x in masks if x["family"] == "ac5102"], "event")
    layers, nodes = geo.readback(root, pins, stage.film.OUT, stage.V457, ["LAYER_RUNS.csv", "NODES.csv"])
    native, = geo.readback(root, pins, stage.sel.OUT, audio.prompts.V452, ["NATIVE_SOURCES.csv"])
    per_event, earlier = stage.sel.grouped(placements), geo.keyed(prior, "row")
    layers, nodes, native = stage.sel.grouped(layers), stage.sel.grouped(nodes), geo.keyed(native, "identity")
    options, tracks = [], []
    for link in sorted(pairs, key=lambda x: int(x["compact_row"])):
        row = grid[link["compact_row"]]
        prep, action = link["preparation"], link["compact"]
        result, parts = row_bounds(link, row, stops[row["col_7"]], *picture(prep, layers, nodes, native),
                                   per_event[prep], per_event[action], refs, earlier.pop(row["row"], None), waves)
        options.append(result)
        tracks.extend(parts)
    check(not earlier and len(options) == len({x["row"] for x in options}) == 40 and len(tracks) == 168,
          "incomplete action matrix")
    check([(z["row"], z["later_stop"]) for z in options if not z["stop_includes_3"]] ==
          [("66", "ac5102_097")], "slot 3 exception changed")
    summary = dict(voice_hazards=len(cuts), by_cause=Counter(c["reason"] for c in cuts),
                   no_full_site=sorted(target), clock_population=len(all_clocks), pool=len(pool),
                   rows=len(options), preparations=len({x["preparation"] for x in options}),
                   voice_overruns=sum(bool(x["past"]) for x in options),
                   possible_voice_conflicts=sum(bool(x["missing_at_next_voice"]) for x in options),
                   voice_cycles_insufficient=sum(x["voice_exit"] < x["handoff_exit"] for x in options),
                   tied_rows=sum(x["same_tick_pending"] for x in options), render_allowed=False, upload=False,
                   human_approved=False, scope="Edit tests only. No measured switch. Even a complete loop cannot "
                   "resolve internal same-slot ties, sibling order, signal policy or actual voice release.")
    return fam.stages.policy.outputs(summary, pins, CUTS=cuts, UNIQUE_GAPS=unavailable, ROWS=options, TRACKS=tracks)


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
