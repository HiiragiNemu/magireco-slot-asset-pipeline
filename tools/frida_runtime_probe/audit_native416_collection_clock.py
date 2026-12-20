"""Trace two hypothetical native-416 collection edits to original picture slots, not game playback."""
import argparse
from collections import Counter
from pathlib import Path

from . import audit_native416_review_desk as desk
from .audit_final_media_history import check, sha

geo, fam, trim, mapping = desk.geo, desk.fam, desk.trim, desk.mapping
units, tails, SPF = mapping.units, mapping.tails, mapping.SPF
OUT = "native416_collection_clock_v582_20261216"


def slot_map(clock, layers, bank):
    body = []
    check("|".join(z["identity"] for z in layers) == clock["raw_layers"] and
          len({z["element"] for z in layers}) == len(layers), "slot order")
    for z in layers:
        n = int(z["source_frames"])
        check(n > 0 and int(z["first"]) == len(body) and int(z["end"]) == len(body)+n
              and int(z["layout_frames"]) == n and int(z["cut_frames"]) == int(clock["cut"])
              and (z["width"], z["height"], z["role"], z["status"], z["blend"], z["opacity"], z["xy"])
              == ("416", "232", "primary", "STRUCTURAL_KEY", "0", "1.0", "[512.0, 288.0]"), "unsafe slot")
        for i in range(n):
            key = z["identity"], i
            check(key in bank, "unresolved ordinal")
            body.append((z["element"], *key, bank[key]))
    check(len(body) == int(clock["scene"]), "scene gap")
    return body


def schedule(body, cut, loop, mode, size):
    """Use authored time through the cut. Beyond it finish the source, then hold for the edit."""
    n = len(body)
    check(n > 0 and cut > 0 and size >= n and
          ((mode == 1 and loop == 0) or (mode == 3 and 0 < loop < n)), "invalid scene")
    selection = []
    for i in range(cut):
        pos = mapping.player.loops.scene_frame_at(event_frame=i, key_start_frame=0, scene_start_frame=0,
                 scene_end_frame_inclusive=n-1, scene_loop_frame=loop, motion_mode=mode)
        check(0 <= pos < n and (i >= n or pos == i), "unexpected request")
        selection.append(("PRIMARY" if i < n else ("PARENT_LOOP" if mode == 3 else "PARENT_HOLD"), *body[pos]))
    for i in range(cut, size):
        if i < n:
            selection.append(("SOURCE_COMPLETION", *body[i]))
        else:
            selection.append(("EDIT_HOLD", *selection[-1][1:]))
    check(all(z[0] == "PARENT_HOLD" and z[1:] == selection[size-1][1:]
              for z in selection[size:]), "missing non-static request")
    return selection


def compress(group, event, start, out, selection):
    spans = []
    for i, (policy, slot, identity, index, _) in enumerate(selection):
        step = int(policy not in ("PARENT_HOLD", "EDIT_HOLD"))
        if not spans or (policy, slot, identity, index) != (spans[-1]["policy"], spans[-1]["slot"],
                                                          spans[-1]["identity"], spans[-1]["next_index"]):
            spans.append(dict(group=group, event=event, first=start+i, end=start+i, out=out+i, out_end=out+i,
                              policy=policy, slot=slot, identity=identity, source_index=index,
                              step=step, next_index=index))
        spans[-1]["end"] += 1
        spans[-1]["out_end"] += 1
        spans[-1]["next_index"] += step
    return spans


def expand(spans, bank):
    result = []
    for z in spans:
        n = z["out_end"]-z["out"]
        check(n > 0 and z["out"] == len(result) and n == z["end"]-z["first"] and
              z["step"] in (0, 1) and z["source_index"]+n*z["step"] == z["next_index"], "gap in EDL")
        for i in range(n):
            k = z["identity"], z["source_index"]+i*z["step"]
            check(k in bank, "missing source")
            result.append((z["event"], z["first"]+i, z["policy"], z["slot"], *k, bank[k]))
    return result


def validate_audio(cue, chapter):
    start, stop = int(chapter["out"])*SPF, int(chapter["out_end"])*SPF
    a, b = int(cue["new_start"]), int(cue["new_end"])
    n = int(cue["samples"])
    changed = int(cue["trimmed"])
    check(start <= a < b <= stop and a-start == int(cue["local"]) and b-a == n and
          changed == int(cue["old_samples"])-n >= 0 and float(cue["new_omitted_peak"]) == 0 and
          (not changed or (cue["bus"] == "SE" and b == stop)), "unsafe sample window")


def shared_positions(g, records):
    seen, pairs = {}, []
    for i, (name, role, key) in enumerate(records):
        if key in seen:
            j = seen[key]
            check(records[j][0] != name and key[2] == tails.EMPTY, "unexpected repetition")
            if key[1] != tails.SILENCE:
                protect = "ACTIVE_MIX"
            elif role == "EDIT_HOLD":
                protect = "FIRST_SILENT_HOLD"
            else:
                check(role == "PRIMARY", "unknown silent repetition")
                protect = "AUTHORED_PICTURE"
            pairs.append(dict(group=g, left=j, right=i, left_event=records[j][0], right_event=name,
                              role=role, preserve=protect, remove=False))
        else:
            seen[key] = i
    return pairs


def fingerprint(values):
    return sha("".join(values).encode())


def build(root):
    pins = {}
    layers, = geo.readback(root, pins, units.audit.cz.sc.OUT, units.audit.cz.V320, ["LAYERS.csv"])
    clocks, aliases = geo.readback(root, pins, units.OUT, mapping.audit.V411,
                                   ["BASE_CLOCKS.csv", "REPEATED_SOURCES.csv"])
    frames, = geo.readback(root, pins, mapping.audit.OUT, tails.V488, ["FRAMES.csv"])
    chapters, omitted, pages, calls, paths, prior = geo.readback(root, pins, tails.OUT, mapping.V490,
        ["CHAPTERS.csv", "OMITTED.csv", "PAGES.csv", "CALLS.csv", "ROUTES.csv", "GROUPS.csv"])
    phases, trials = geo.readback(root, pins, mapping.OUT, trim.exits.cycles.replay.V575, ["FRAMES.csv", "TRIALS.csv"])
    joins, rocket = geo.readback(root, pins, trim.exits.OUT, trim.V579, ["EDITS.csv", "ROCKET.csv"])
    mixes, = geo.readback(root, pins, trim.OUT, desk.V580, ["GROUPS.csv"])
    origins, edits, decisions = (geo.keyed(a, "event") for a in (clocks, chapters, joins))
    check(origins.keys() == edits.keys() == decisions.keys() and len(origins) == 19 and
          sum(bool(z["edit_next"]) for z in joins) == 17 and len(paths) == 45 and
          len(phases) == 251 and len(omitted) == 88 and len(pages) == 36 and SPF == 1600 and
          Counter(z["bus"] for z in calls) == {"VOICE": 18, "SE": 20}, "scope drift")
    for row in calls:
        validate_audio(row, edits[row["event"]])
    bank = {}
    for z in frames:
        key = z["identity"], int(z["source_index"])
        check(bank.setdefault(key, z["picture_pair"]) == z["picture_pair"], "unstable frame")
    for z in aliases:
        for i in range(int(z["frames"])):
            value = bank[z["first"], i]
            check(value == bank.setdefault((z["second"], i), value), "unstable alias")
    check([x["identity"] for x in rocket] == ["patch:1526", "patch:1527"]
          and {x["raw_sha256"] for x in rocket} == {z["raw_sha256"] for z in aliases if z["second"] == "patch:1527"},
          "wrong raw binding")
    counts = Counter(z["picture_pair"] for z in frames)
    scheduled, details, repeats, groups, windows = [], [], [], [], Counter()
    for g in ("7", "8"):
        scope = [x for x in frames if x["group"] == g]
        check([int(x["frame"]) for x in scope] == list(range(len(scope))), "old gap")
        expected = {int(x["previous"]): x for x in phases if x["group"] == g}
        trial, = [x for x in trials if x["group"] == g and x["rule"] == "PHASE_HOLD"]
        baseline, = [x for x in prior if x["group"] == g]
        mix, = [x for x in mixes if x["group"] == g]
        old_keys, compact, plan, replay = [], [], [], []
        items = [x for x in chapters if x["group"] == g]
        for j, ch in enumerate(items):
            e = ch["event"]
            first, end, out, out_end = (int(ch[k]) for k in ("first", "end", "out", "out_end"))
            clock = origins[e]
            cut, loop, mode = (int(clock[k]) for k in ("cut", "loop", "mode"))
            selected = [z for z in layers if z["host"] == clock["host"] and z["event"] == e]
            body = slot_map(clock, selected, bank)
            sel = schedule(body, cut, loop, mode, end-first)
            check(first == len(old_keys) and out == len(compact) and 0 < out_end-out <= end-first and
                  fingerprint(z[-1] for z in sel[:cut]) == clock["request_sha256"], "cut mismatch")
            take = out_end-out
            prev = scope[first:end]
            check(set(x["picture_pair"] for x in prev) == {x[-1] for x in sel[:take]} and
                  all(x[0] == "PARENT_HOLD" for x in sel[take:cut]), "incomplete chapter")
            for i, (orig, slot) in enumerate(zip(prev, sel[:end-first], strict=True)):
                role, _, ident, index, picture = slot
                k = first+i
                ref = expected.get(k)
                proposed = (ref["source"], int(ref["source_index"]), ref["phase_key"]) if ref else (
                    orig["identity"], int(orig["source_index"]), orig["picture_pair"])
                check(e == orig["event"] and slot[2:] == proposed, "different local frame")
                if role == "SOURCE_COMPLETION":
                    check(counts[picture] == 1 and orig["held"] == "False", "not a unique completion")
                old_keys.append((picture, orig["stereo"], orig["text"]))
                if i < take:
                    at = out+i
                    active = sorted((p["edition"], p["text"]) for p in pages if p["group"] == g and
                                    int(p["first"]) <= at < int(p["end"]))
                    check(sha(repr(tuple(active)).encode()) == orig["text"], "page not aligned")
                    compact.append((e, role, old_keys[-1]))
                    replay.append((e, k, *slot))
                    windows[role] += 1
            plan.extend(compress(g, e, first, out, sel[:take]))
            edge = decisions[e]
            check(edge["edit_next"] == (items[j+1]["event"] if j+1 < len(items) else ""),
                  "changed edit order")
            details.append(dict(group=g, event=e, out=out, end=out_end, cut=cut, scene=len(body), old=end-first,
                                missing_requests=max(0, cut-take), beyond_cut=max(0, take-cut),
                                unique_beyond=sum(x[0] == "SOURCE_COMPLETION" for x in sel[:take]),
                                phase_changes=sum(a["picture_pair"] != b[-1] for a, b in zip(prev, sel[:take])),
                                signature=fingerprint("".join(k) for _, _, k in compact[out:]),
                                join_in_routes=None if not edge["edit_next"] else int(edge["match"]) > 0))
        delete = [x for x in omitted if x["group"] == g]
        drop = {int(z["old"]) for z in delete}
        check(expand(plan, bank) == replay and len(scope) == len(old_keys) and
              not mapping.trial_check(old_keys, delete) and [k for _, _, k in compact] ==
              [k for i, k in enumerate(old_keys) if i not in drop], "timing drift")
        for i, field in enumerate(("picture", "sound", "text")):
            check(fingerprint(k[i] for k in old_keys) == trial[field], "trial changed")
        shared = shared_positions(g, compact)
        check(len(compact) == int(mix["compact_frames"]) == int(baseline["after"]) and
              len(shared) == int(trial["repeats_after"]) and mix["compact_pcm"] == baseline["pcm_sha256"] and
              mix["unaltered_decode_exact"] == "True", "wrong master")
        repeats.extend(shared)
        scheduled.extend(plan)
        groups.append(dict(group=g, frames=len(compact), spans=len(plan), repeats=len(shared),
                           plan_key=fingerprint("".join(k) for _, _, k in compact),
                           pcm=mix["compact_pcm"], aac_trial=mix["compact_payload"], render=False))
    reasons = Counter(z["preserve"] for z in repeats)
    open_rows = [z for z in paths if z["deferred"]]
    check(reasons == {"AUTHORED_PICTURE": 6, "ACTIVE_MIX": 30, "FIRST_SILENT_HOLD": 1}
          and len({z["signature"] for z in details}) == 19 and windows["SOURCE_COMPLETION"] == 392
          and sum(z["phase_changes"] for z in details) == 194 and len(open_rows) == 19
          and len({f.split(":")[0] for z in open_rows for f in z["deferred"].split("|")}) == 4,
          "unexpected coverage")
    summary = dict(chapters=len(details), policies=dict(windows), shared=dict(reasons), spans=len(scheduled),
                   open_rows=len(open_rows), frames=sum(windows.values()), changed=194, silent_omissions=len(omitted),
                   render_allowed=False, human_approved=False, upload=False, media_changed=False,
                   scope="Editorial base-picture plan and prior mix, not elapsed game time or layer approval. "
                         "The old request 10404 one-sample boundary remains open. Do not cut delivery AAC.")
    return fam.stages.policy.outputs(summary, pins, EDL=scheduled, CHAPTERS=details, GROUPS=groups, SHARED=repeats,
                                     OPEN_ROWS=open_rows)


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
