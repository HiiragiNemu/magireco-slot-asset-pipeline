"""ac5102: separate exact shared body runs from prompt, branch and recording identity."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import audit_native416_selector_stages as stages
from . import audit_ac5102_picture_clocks as film
from .audit_final_media_history import check, sha

prev, geo, sel = stages.prior, stages.geo, stages.sel
OUT = "ac5102_stage_overlaps_v463_20261216"
V462 = "E63140AFD3BF583895151672AF3846CC48E0B2606D9F89C7700DDD087012D8A0"
V461 = "7670637886C9B3817CF836EE46F1B20C644BE96E8DA0DD03A4E55157EC381D60"
V457 = "FB61F603239A2AF90A15F28D7C4A74C870C49D782084F47D88F3FA9E6FFC18F5"


def expand(rows, n, role, sources):
    """Use actual first cycle and repeat offsets. A byte-identical still is not a timeline."""
    out = [None]*n
    for z in rows:
        if z["role"] != role:
            continue
        key = z["source"]
        if role == "NATIVE_BODY":
            ref = sources[key]
            check(ref["status"] == "BOUND_NOT_SCHEDULED" and int(ref["frames"]) > 0 and
                  z["operation"] == "source_over" and z["slot"] == "5", "wrong body placement")
        spans = json.loads(z["runs"])
        check(sum(end-a for a, end, _ in spans) == int(z["ticks"]) and n == int(z["parent_frames"]),
              "span denominator")
        for a, end, off in spans:
            check(0 <= a < end <= n and off >= 0 and
                  (role != "NATIVE_BODY" or off+end-a <= int(ref["frames"])), "source bounds")
            for t in range(a, end):
                check(out[t] is None, "two active siblings")
                out[t] = key, off+t-a
    if role == "NATIVE_BODY":
        check(all(out), "unbound body")
    return out


def matching_span(longer, shorter):
    # Anchor by physical source AND frame within the source, not visual proximity.
    matches = [i for i, p in enumerate(longer) if p == shorter[0]]
    check(len(matches) == 1 and matches[0] > 0, "missing or ambiguous first frame")
    off = matches[0]
    n = min(len(longer)-off, len(shorter))
    check(longer[off:off+n] == shorter[:n] and set(shorter) <= set(longer), "new source or shifted phase")
    return off, n


def pairing(full, tail, refs, layers, sounds, sources):
    left, right = full["event"], tail["event"]
    a, b = [expand(layers[z["event"]], int(z["frames"]), "NATIVE_BODY", sources) for z in (full, tail)]
    start, n = matching_span(a, b)
    la, lb = [expand(layers[z["event"]], int(z["frames"]), "BUTTON", sources) for z in (full, tail)]
    check(any(la) and any(lb) and la.index(next(v for v in la if v)) == int(full["frame"])
          and lb.index(next(v for v in lb if v)) == int(tail["frame"]), "missing button")
    shift = int(full["frame"])-start-int(tail["frame"])
    prompt = (full["voice_request"], full["se_request"])
    check(prompt == (tail["voice_request"], tail["se_request"]), "different button cues")
    pair = [geo.keyed(sounds[z], "request") for z in (left, right)]
    shared = pair[0].keys() & pair[1].keys()
    check(set(prompt) <= shared, "missing prompt")
    moves = {}
    for q in sorted(shared):
        x, y = pair[0][q], pair[1][q]
        check(all(x[k] == y[k] for k in ("slot", "bus", "pcm_sha256", "samples", "source_sha256")),
              "request identity drift")
        delta = int(x["start"])-start*1600-int(y["start"])
        check(delta % 1600 == 0, "sub-frame shift")
        moves[q] = delta//1600
    check(all(moves[q] == shift for q in prompt), "prompt clock disagreement")
    voice = {q: v for q, v in moves.items() if q not in prompt and pair[0][q]["bus"] == "VOICE"}
    extra = pair[1].keys()-shared
    check(len(extra) == 1 and pair[1][next(iter(extra))]["bus"] == "SE", "unknown branch difference")
    unique, = extra
    check(all(z["col_4"] == left for z in refs[left]) and len(refs[left]) == 2 and
          sum(bool(z["col_2"]) for z in refs[left]) == 1, "wrong longer variant")
    single, = refs[right]
    check(single["col_2"] and single["col_2"] not in {z["col_2"] for z in refs[left]}, "wrong preparation")
    return dict(speaker=full["speaker_code"], button=full["button"], extended=left, compact=right,
                extended_rows="|".join(z["row"] for z in refs[left]), compact_row=single["row"],
                preparation=single["col_2"], offset=start, shared_body_ticks=n,
                shared_body_sha256=sel.digest(b[:n]), end_delta=len(a)-start-len(b),
                button_delta=shift, button_layer_different=sum(x != y for x, y in zip(la[start:start+n], lb[:n],
                                                                                     strict=True)),
                body_voice_deltas=json.dumps(voice, sort_keys=True), shifted_body_voices=sum(v != 0 for v in voice.values()),
                shared_request_deltas=json.dumps(moves, sort_keys=True),
                extended_only_requests="|".join(sorted(pair[0].keys()-shared, key=int)),
                compact_only_se=unique, compact_only_pcm=pair[1][unique]["pcm_sha256"], delete_compact=False)


def preparation_bounds(parent, loop, start, samples, first):
    """Minimum conditional bounds, not a game exit or an instruction to extend."""
    check(0 < loop < parent and 0 <= start < parent*1600 and samples > 0 and
          (first is None or first >= 0), "invalid preparation")
    period = parent-loop
    past = max(0, start+samples-parent*1600)
    # Carry until next PLAY vs. require natural EOS before the next scene begins.
    q = period*1600
    return dict(period=period, past=past, extra_frames_to_eos=(past+1599)//1600,
                extra_whole_cycles_to_eos=(past+q-1)//q,
                extra_frames_to_next=None if first is None else (max(0, past-first)+1599)//1600)


def bounds(tests, refs, scenes, nodes, placements):
    sites = {(z["event"], z["request"]): z for z in placements}
    out = []
    for z in tests:
        prep, action = z["preparation"], z["action"]
        row, = refs[action]
        check((row["row"], row["col_2"]) == (z["row"], prep) and row["active_3"] == prep and
              row["active_4"] == action and not scenes[prep]["signal"], "changed row")
        node, = [v for v in nodes[prep] if v["role"] == "NATIVE_BODY"]
        length = int(scenes[prep]["frames"])
        check(node["start"] == "0" and int(node["end_exclusive"]) == length and
              json.loads(node["flags"]) == [0, 3, 1], "unaligned preparation")
        x = sites[prep, z["request"]]
        first = int(z["next_start"]) if z["next_start"] else None
        check(x["slot"] == "8" and x["bus"] == "VOICE" and
              (first is None or int(sites[action, z["next_request"]]["start"]) == first), "different voice start")
        estimate = preparation_bounds(length, int(node["loop"]), int(x["start"]), int(x["samples"]), first)
        check(estimate["past"] == int(z["tail"]) and (first is None or
              int(z["gap_needed_if_replaced"]) == max(0, estimate["past"]-first)), "v461 contradiction")
        out.append(dict(row=row["row"], preparation=prep, action=action, request=x["request"],
                        next_request=z["next_request"], parent_frames=length, first_sample=x["start"],
                        samples=x["samples"], next_sample=first, loop=node["loop"], **estimate,
                        actual_exit="NOT_OBSERVED", render_allowed=False))
    return out


def build(root):
    pins = {}
    grid, = geo.readback(root, pins, stages.OUT, V462, ["GRID.csv"])
    sites, tests = geo.readback(root, pins, prev.OUT, V461, ["PLACEMENTS.csv", "PREP_TO_ACTION.csv"])
    layers, nodes = geo.readback(root, pins, film.OUT, V457, ["LAYER_RUNS.csv", "NODES.csv"])
    buttons, = geo.readback(root, pins, prev.audio.prompts.OUT, prev.audio.V453, ["BUTTONS.csv"])
    src, scenes = geo.readback(root, pins, sel.OUT, prev.audio.prompts.V452, ["NATIVE_SOURCES.csv", "EVENTS.csv"])
    refs = sel.grouped([x for x in grid if x["family"] == sel.F], "col_4")
    images, sounds = sel.grouped(layers), sel.grouped(sites)
    sources = geo.keyed(src, "identity")
    people = sel.grouped(buttons, "speaker_code")
    pairs = []
    for _, variants in sorted(people.items()):
        for _, group in sorted(sel.grouped(variants, "button").items()):
            # Find by reuse and shared body material. Never infer a route from a filename.
            full, = [z for z in group if len(refs[z["event"]]) == 2]
            long_ids = {t["source"] for t in images[full["event"]] if t["role"] == "NATIVE_BODY"}
            short, = [z for z in group if z != full and any(t["source"] in long_ids
                      for t in images[z["event"]] if t["role"] == "NATIVE_BODY")]
            pairs.append(pairing(full, short, refs, images, sounds, sources))
    cases = bounds(tests, refs, geo.keyed(scenes, "event"), sel.grouped(nodes), sites)
    bodies = {z["shared_body_sha256"]: z["shared_body_ticks"] for z in pairs}
    extra = {z["compact_only_pcm"] for z in pairs}
    compact = {b["compact"] for b in pairs}
    outside = {z["pcm_sha256"] for z in sites if z["event"] not in compact}
    check(len(cases) == 16 and len(people) == 10 and len(pairs) == 40 and len(bodies) == 10 and
          len(extra) == 10 and not extra & outside, "unexpected coverage")
    summary = dict(pairs=len(pairs), different_bodies=len(bodies), shared_once=sum(bodies.values()),
                   shared_all_buttons=sum(x["shared_body_ticks"] for x in pairs),
                   different_end=sum(bool(x["end_delta"]) for x in pairs),
                   shifted_buttons=sum(bool(x["button_delta"]) for x in pairs),
                   layer_differences=sum(x["button_layer_different"] for x in pairs),
                   shifted_voices=sum(x["shifted_body_voices"] for x in pairs), compact_only_pcm=len(extra),
                   prep_rows=len(cases), render_allowed=False, human_approved=False, upload=False,
                   scope="Conditional body source+offset equality, not composite equality. No automatic drops "
                         "or extensions; bounds do not establish the length of a trigger state.")
    return stages.policy.outputs(summary, pins, PAIRS=pairs, PREPARATION=cases)


def run(root, mode):
    docs = build(root)
    stages.cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
