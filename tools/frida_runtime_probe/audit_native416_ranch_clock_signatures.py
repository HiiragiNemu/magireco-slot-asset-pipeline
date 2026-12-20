"""Identify which victory-effect clocks are distinguishable before and after the 60-frame lead."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import audit_native416_ranch_conservation as edit
from . import audit_native416_resume_gates as gates
from .audit_final_media_history import check, sha

geo, fam, stages, recut, fifo = edit.geo, edit.fam, edit.stages, edit.recut, edit.fifo
OUT = "native416_ranch_clock_signatures_v544_20261216"
HOST = "ac8040_shouri_EF_small"
IDS = ("patch:1811", "patch:1812")
LEVELS = {"ac1102": ("3", 535), "ac1103": ("2", 518), "ac1104": ("5", 474)}
V320 = ["native416_scene_clocks_v320_20261213","98471737118648D1548099B7599E5C4BCD93FDD22DA79BD40E497B705D8CC436"]
V362 = ["native416_resume_gates_v362_20261213","890EA6CEF384AFAFB85D0EB2736FAC5A4B8034A49A194B62E1DF32608ACE8854"]
V364 = ["native416_request_policy_v364_20261213","D04F5FE6198A8C1BAD4C49181E4F5EAD04D80F6C38A661DB581AA5BE30054577"]


def trajectory(last, n):
    check(type(n) is int and n >= 2 and
          (last is None or type(last) is int and 0 <= last < 260), "unsupported source clock")
    f = 0 if last is None else last+1
    seq = []
    for _ in range(n):
        if f == 260:
            f = 60
        seq.append(f)
        f += 1
    return tuple(seq)


def validate_sources(sources):
    rows = [z for z in sources if z["identity"] in IDS]
    check(len(rows) == 2, "wrong victory sources")
    planes = edit.ranch.source_keys(rows)
    check([len(planes[i]) for i in IDS] == [60, 200], "wrong lead or loop")
    joined = planes[IDS[0]]+planes[IDS[1]]
    check(all(pair[:2] == (256, 144) for pair in joined) and
          all(len({pair[k] for pair in joined}) == 260 for k in (2, 3)), "ambiguous source signatures")
    return joined


def timeline(rows, size):
    result = [None]*size
    for z in rows:
        local = int(z["local_first"])
        indices = recut.dual.indices(z, size).T
        check(sha(indices.tobytes()) == z["frame_map_sha256"] and
              len(indices) == int(z["destinations"]), "different placement")
        for i, j in indices:
            check(result[i] is None, "two simultaneous ordinary planes")
            result[i] = local+int(j)
    check(None not in result, "uncovered effect")
    return tuple(result)


def recut_clock(root, pins, gates_by_event):
    sources, schedule = edit.read_old(root, pins, "SOURCES.csv", "SCHEDULE.csv")
    planes = validate_sources(sources)
    spans, mapped = edit.read_edit(root, pins, "SPANS.csv", "FRAME_MAP.csv")
    tracked = []
    for span in edit.typed(spans):
        name = span["event"]
        if name not in gates_by_event:
            continue
        gate = gates_by_event[name]
        n, first = span["frames"], span["start_frame"]
        layers = [z for z in schedule if z["event"] == name and z["identity"] in IDS]
        check(n == span["old_frames"] == int(gate["cut_frames"]) and
              {z["identity"] for z in layers} == set(IDS) and len(layers) == 2 and
              all(z["slot"] == "5" and z["mode"] == "3" and z["host"] == HOST
                  and json.loads(z["node_flags"]) == [0, 1, int(gate["static_resume_enabled"])]
                  for z in layers), "ranch clock declaration")
        seq = timeline(layers, n)
        mapping = [z for z in mapped if z["event"] == name]
        check(len(mapping) == n and seq == trajectory(None, n) and
              all(z["target"] == name and int(z["frame"]) == int(z["local"]) == i
                  and int(z["new"]) == first+i and z["old"] == z["picture_from"]
                  for i, z in enumerate(mapping)), "not a full detached schedule")
        tracked.append(dict(event=name, first=first, end=first+n, first_clock=seq[0], last_clock=seq[-1],
                            lead=seq.count(0), passes=seq.count(60), resume_flag=gate["static_resume_enabled"],
                            schedule="DETACHED", observed=False))
    check(len(tracked) == 3 and tracked[-2]["last_clock"] == 259 and
          tracked[-2]["end"] == tracked[-1]["first"] == 2992, "held ranch boundary")
    return planes, tracked


def certify_pairs(root, pins, pairs, subjects):
    holds, = geo.readback(root, pins, fifo.locks.WATCH, fifo.locks.V483, ["HOLDS.csv"])
    events, cuts, hosts, layers = geo.readback(root, pins, *V320,
                                              ["EVENTS.csv", "CUTS.csv", "HOSTS.csv", "LAYERS.csv"])
    keys = geo.keyed(subjects, "event")
    check(len(keys) == 9 and len(pairs) == 3 and len(set(z["path"] for z in subjects)) == 1, "gate set")
    event_map = geo.keyed([z for z in events if z["event"] in keys], "event")
    for e, gate in keys.items():
        host, = [z for z in hosts if z["event"] == e and z["host"] == HOST]
        cut, = [z for z in cuts if z["event"] == e and z["cut"] == e and z["role"] == "primary"]
        check(host["start"] == "0" and host["flags"] == "[0, 3, 1]" and host["loop"] == "60"
              and host["frames"] == "260" and host["cut_frames"] == gate["cut_frames"] == cut["cut_frames"]
              and gate["slot"] == "5" and gate["observed_transition"] == "False"
              and host["sha256"] == "B328678C5F9C7A5AC48FCD9C8D2978CC9555E2D4DB88B1A187E3F21B5C33B52D"
              and gate["resource_hash"] == "f54ef94f69da30e9" and cut["sha256"] == gate["cut_sha256"]
              and gate["static_resume_enabled"] == str(int(gate["role"] == "following")), "gate identity")
        rows = [z for z in layers if z["event"] == e and z["host"] == HOST]
        check(len(rows) == 4 and {(z["identity"], z["first"], z["end"], z["status"]) for z in rows} ==
              {("", "0", "60", "NO_TABLE_NAME"), ("", "60", "260", "NO_TABLE_NAME"),
               (IDS[0], "0", "60", "STRUCTURAL_KEY"), (IDS[1], "60", "260", "STRUCTURAL_KEY")},
              "unexpected path for victory layer")
    seen = set()
    for pair in pairs:
        a, b = pair["earlier"], pair["later"]
        family = event_map[a]["family"]
        group, n = LEVELS[family]
        held = [z for z in holds if z["family"] == family]
        check(family not in seen and len(held) == 3 and all(z["status"] == "HOLD_REVIEW_AND_UPLOAD"
              and z["group"] == group for z in held), "group no longer held")
        seen.add(family)
        check(event_map[b]["family"] == family and keys[a]["role"] == "preceding" and
              keys[b]["role"] == "following" and keys[a]["key_index"] == keys[b]["key_index"]
              and keys[a]["cut_frames"] == "260" and int(keys[b]["cut_frames"]) == n
              and event_map[a]["routes"] == pair["row"]+":0" and event_map[b]["routes"] == pair["row"]+":2"
              and event_map[a]["kind"] == event_map[b]["kind"] == pair["kind"]
              and pair["fallback_if_scanned"].split("|") == [event_map[k]["code"] for k in (a, a, b)]
              and not pair["actual_request_path"] and not pair["actual_key"] and
              pair["status"] == "HOLD_REQUIRE_SAME_PLAYLIST_HANDOFF", "new transition evidence")
    return keys

def verify_cases(scenarios):
    check(len(scenarios) == 8 and len({(z["entry"], z["scenario"]) for z in scenarios}) == 8, "branch set")
    for z in scenarios:
        enabled = z["entry"] == "PlayAnimation"
        check(z["entry"] in ("PlayAnimation", "DevicePlayEvent") and z["clear"] == str(int(not enabled))
              and z["result"] == ("CALL_RESUME" if enabled and z["operation_order"] in
                                   ("play_B|calc", "play_blank|play_B|calc") else "NO_PREDECESSOR"),
              "wrong predecessor condition")
    check(sum(z["result"] == "CALL_RESUME" for z in scenarios) == 2, "resume branch count")


def phases(planes, pairs, clocks, predictions):
    reset, direct = trajectory(None, 535), trajectory(259, 535)
    check(len(predictions) == 535 and all((int(z["local"]), int(z["detached"]), int(z["uninterrupted"])) ==
          (i, reset[i], direct[i]) and int(z["alpha_changes_above_32"]) > 0 for i, z in enumerate(predictions)),
          "prediction changed")
    cases = []
    check(len(clocks) == 261, "incomplete previous frame domain")
    for row, last in zip(clocks, [None, *range(260)], strict=True):
        seq = trajectory(last, 535)
        check(row["if_last_frame"] == ("" if last is None else str(last)) and
              seq[:2] == (int(row["first"]), int(row["next"])) and
              all(seq[i] == gates.requested(i, last) for i in (0, 1, 59, 60, 259, 260, 534)),
              "different formula")
        for pair in pairs:
            family = pair["later"].split("_")[0]
            group, size = LEVELS[family]
            # Both source planes are individually injective over the 260 local frames.
            # Equality does not imply the same composite frame after blending.
            different = [i for i in range(size) if reset[i] != seq[i]]
            check(len(different) == (0 if last is None else 60 if last == 199 else size),
                  "unexpected phase convergence")
            cases.append(dict(group=group, earlier=pair["earlier"], later=pair["later"], row=pair["row"],
                              last=last, start=seq[0], second=seq[1], at_60=seq[60],
                              color_sha256=planes[seq[0]][2], alpha_sha256=planes[seq[0]][3],
                              source_frames=size, changes=len(different),
                              last_difference=different[-1] if different else None,
                              first_collision=seq[0] == 60, observed=False))
    return cases


def build(root):
    pins = {}
    subjects, predictions = geo.readback(root, pins, *V362, ["GATES.csv", "PREDICTIONS.csv"])
    pairs, scenarios, clocks = geo.readback(root, pins, *V364,
                                           ["PAIRS.csv", "SCENARIOS.csv", "CONDITIONAL_CLOCKS.csv"])
    validate = certify_pairs(root, pins, pairs, subjects)
    planes, tracked = recut_clock(root, pins, validate)
    verify_cases(scenarios)
    cases = phases(planes, pairs, clocks, predictions)
    matrix = []
    for t in (0, 1, 4, 15, 59, 60, 61, 259, 260, 473):
        by = Counter(trajectory(k, t+2)[t:] for k in [None, *range(260)])
        check(len(by) == max(260-t, 200), "frame ambiguity")
        matrix.append(dict(local=t, unique_two_sample_sequences=len(by), largest_equivalence=max(by.values()),
                           reset_matches_last="199" if t >= 60 else "", live_observation=False))
    summary = dict(groups=[2, 3, 5], clocks_per_pair=261, cases=len(cases), observed=0, unique_planes=260,
                   first_equivalence=[59, 259], reset_collision_after_60=199, reset_ranch_at=2992,
                   review_changed=False, human_approved=False, upload=False, render_allowed=False,
                   scope="Hypotheses for the ordinary effect only; not screenshots or live playback. "
                         "Check previous and first two source frames on the same playlist, plus intervening "
                         "calculation and clear state. Later-only agreement cannot settle the lead.")
    return stages.policy.outputs(summary, pins, CLOCKS=cases, EDIT=tracked, IDENTIFIABILITY=matrix)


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
