"""Cross-check the current paint/rocket edits against parent ticks, audio, text and optional trims."""
import argparse
from collections import Counter
from pathlib import Path

from . import audit_native416_paint_rocket_tails as tails
from .audit_final_media_history import check, sha

fam, geo, SPF = tails.fam, tails.geo, tails.SPF
audit = tails.audit
units, player = audit.units, audit.units.player
OUT = "native416_paint_rocket_phase_map_v575_20261216"
V490 = "D003D5677D1EF131FBE68408C6F0F0AF1BCDA67898587E611959C7FAF46643A5"


def alternatives(old, request, first, period):
    """Only for a terminal hold within the cut. No changing an unrelated picture outside a cut."""
    n = len(request)
    check(0 < period <= first < n <= len(old) and old[:first] == request[:first] and
          len(set(old[first-1:])) == 1 and len(set(old[first-period:first])) == period,
          "not a unique cycle and held suffix")
    cycle = old[first-period:first]
    trial = old[:first]+[cycle[(k-first) % period] for k in range(first, len(old))]
    check(trial[:n] == request, "not a confirmed interval")
    return request+[request[-1]]*(len(old)-n), trial


def trial_check(keys, deleted):
    failed = []
    for z in deleted:
        i, j = int(z["old"]), int(z["retained_source"])
        check(0 <= j < i < len(keys) and z["silent"] == "True" and z["text"] == "False"
              and keys[i][1:] == keys[j][1:] == (tails.SILENCE, tails.EMPTY), "sound or caption would be cut")
        if keys[i] != keys[j]:
            failed.append(i)
    return failed


def voice_span(group, frame, calls):
    a, b = frame*SPF, (frame+1)*SPF
    spans = [(max(a, int(z["new_start"])), min(b, int(z["new_end"]))) for z in calls
             if z["group"] == group and z["bus"] == "VOICE"]
    end, length = a, 0
    for p, q in sorted(spans):
        if q > max(p, end):
            length += q-max(p, end)
            end = q
    return length


def sequences(clocks, ticks, edits, aliases):
    # Rebuild all 19 schedules from the individual authored slots. One of the two equivalent
    # clips isn't in the old cut. Only restore its positions using the verified alias.
    bank = {}
    for z in ticks:
        key = z["identity"], int(z["source_index"])
        h = z["picture_pair"]
        check(h == bank.setdefault(key, h), "same input changed")
    for alias in aliases:
        a, b, count = alias["first"], alias["second"], int(alias["frames"])
        for i in range(count):
            check(bank[a, i] == bank.setdefault((b, i), bank[a, i]), "bad alias")
    pools = {}
    for (name, i), h in sorted(bank.items()):
        seq = pools.setdefault(name, [])
        check(i == len(seq), "missing ordinal")
        seq.append((name, i, h))
    result = {}
    for z in clocks:
        event = z["event"]
        s = edits[event]
        start, end = int(s["first"]), int(s["end"])
        body = [v for k in z["raw_layers"].split("|") for v in pools[k]]
        check(len(body) == int(z["scene"]) and end-start == int(z["edited"])
              and s["group"] == z["group"], "scene changed")
        times = [player.loops.scene_frame_at(event_frame=i, key_start_frame=0, scene_start_frame=0,
                 scene_end_frame_inclusive=len(body)-1, scene_loop_frame=int(z["loop"]), motion_mode=int(z["mode"]))
                 for i in range(int(z["cut"]))]
        requested = [body[k] for k in times]
        segment = [u for u in ticks if u["event"] == event]
        old = [u["picture_pair"] for u in segment]
        new = [v[2] for v in requested]
        check([int(u["frame"]) for u in segment] == list(range(start, end)) and
              sha("".join(new).encode()) == z["request_sha256"] and
              sha("".join(old).encode()) == z["edited_sha256"] and set(new) <= set(old),
              "not source-complete")
        diff = units.difference(old, new)
        check(all(str(v) == z[k] for k, v in diff.items()), "prior clock mismatch")
        if not diff["differing"]:
            continue
        first = diff["first_difference"]
        period = len(body)-int(z["loop"])
        kept, extended = alternatives(old, new, first, period)
        check(all(u["held"] == "True" for u in segment[first:]) and requested[-1][0] == body[-1][0],
              "unproven tail")
        result[event] = (old, requested, kept, extended, first, period)
    return result


def build(root):
    pins = {}
    headers, = geo.readback(root, pins, audit.draft.hub.OUT, audit.draft.V483, ["GROUPS_BY_EDITION.csv"])
    files = [q for q in headers if q["group"] in ("7", "8")]
    check(len(files) == 6 and {(f["group"], f["edition"]) for f in files} ==
          {(g, l) for g in ("7", "8") for l in ("none", "ja", "zh")}, "missing editions")
    for f in files:
        check(f["status"] == "FIRST_WATCH" and f["upload"] == f["approved"] == "False", "review changed")
        geo.history.link(pins, Path(f["path"]), f["sha256"])
    clocks, aliases = geo.readback(root, pins, units.OUT, audit.V411, ["BASE_CLOCKS.csv", "REPEATED_SOURCES.csv"])
    ticks, = geo.readback(root, pins, audit.OUT, tails.V488, ["FRAMES.csv"])
    chapters, removed, calls, captions, paths = geo.readback(root, pins, tails.OUT, V490, [
        "CHAPTERS.csv", "OMITTED.csv", "CALLS.csv", "PAGES.csv", "ROUTES.csv"])
    edits = geo.keyed(chapters, "event")
    check(len(edits) == 19 and edits.keys() == geo.keyed(clocks, "event").keys() and len(paths) == 45 and
          len(removed) == 88 and len(calls) == 38 and len(captions) == 36, "new scope")
    affected = sequences(clocks, ticks, edits, aliases)
    changes, windows, trials, invalid, counts = [], [], [], [], Counter()
    for g in ("7", "8"):
        scope = [z for z in ticks if z["group"] == g]
        check([int(t["frame"]) for t in scope] == list(range(len(scope))) and
              {int(f["frames"]) for f in files if f["group"] == g} == {len(scope)}, "different file")
        delete = [z for z in removed if z["group"] == g]
        omitted = {int(z["old"]) for z in delete}
        original = [tails.key(t) for t in scope]
        sequences_by_rule = {rule: list(original) for rule in ("PRIOR", "PHASE_HOLD", "CONTINUE")}
        for e, (old, request, kept, extended, first, period) in affected.items():
            ch = edits[e]
            if ch["group"] != g:
                continue
            begin, revised, size = int(ch["first"]), int(ch["out"]), int(ch["out_end"])-int(ch["out"])
            cut = len(request)
            check(cut <= size and size+int(ch["removed"]) == len(old), "cut in removed part")
            stats = Counter()
            for i in range(first, len(old)):
                clock = begin+i
                slot = i if i < cut else cut-1
                source, at, key = request[slot]
                check(kept[i] == key and scope[clock]["event"] == e, "wrong boundary")
                text, track = scope[clock]["text"], scope[clock]["stereo"]
                for rule, value in (("PHASE_HOLD", key), ("CONTINUE", extended[i])):
                    sequences_by_rule[rule][clock] = (value, track, text)
                out = revised+i if i < size else None
                check((clock in omitted) == (out is None), "invalid removed index")
                cue = voice_span(g, out, calls) if out is not None else 0
                pages = [(z["edition"], z["text"]) for z in captions if z["group"] == g and
                         out is not None and int(z["first"]) <= out < int(z["end"])]
                check(sha(repr(tuple(sorted(pages))).encode()) == text and
                      (not pages or {p[0] for p in pages} == {"ja", "zh"}), "caption text drift")
                changed = key != old[i]
                active = track != tails.SILENCE
                check(active == (scope[clock]["silent"] == "False"), "silent flag")
                zone = "inside" if i < cut else "outside"
                if changed:
                    stats[zone] += 1
                    stats[zone+"_signal"] += int(active)
                    stats[zone+"_voice"] += int(cue > 0)
                    stats[zone+"_samples"] += cue
                    stats[zone+"_pages"] += int(bool(pages))
                changes.append(dict(group=g, event=e, local=i, previous=clock, shortened=out, phase_hold=changed,
                                    continuous=extended[i] != old[i], active=active, voice_samples=cue, caption=bool(pages),
                                    source=source, source_index=at, previous_source=scope[clock]["identity"],
                                    previous_index=scope[clock]["source_index"], phase_key=key,
                                    continued_key=extended[i], within=i < cut, applied=False))
            counts.update(stats)
            windows.append(dict(group=g, event=e, before=begin+first, stop=begin+cut, end=begin+len(old),
                                shortened=revised+first, shortened_stop=revised+cut, shortened_end=revised+size,
                                cycle=period, last_index=request[-1][1], original_last=scope[begin+cut-1]["source_index"],
                                **{a+b: stats[a+b] for a in ("inside", "outside") for b in
                                   ("", "_signal", "_voice", "_samples", "_pages")}))
        for label, sequence in sequences_by_rule.items():
            failed = trial_check(sequence, delete)
            invalid.extend(dict(group=g, rule=label, frame=i, event=scope[i]["event"],
                                reason="DIFFERENT_PICTURE_AT_SILENT_TRIM", apply=False) for i in failed)
            remaining = [v for i, v in enumerate(sequence) if i not in omitted]
            diff = [i for i, (x, y) in enumerate(zip(original, sequence, strict=True)) if x != y]
            check(all(original[i][1:] == sequence[i][1:] for i in diff) and
                  (failed or set(remaining) == set(sequence)), "unsafe trim or media change")
            trials.append(dict(group=g, rule=label, changed=len(diff), changed_after=len(set(diff)-omitted),
                               repeats=len(sequence)-len(set(sequence)), repeats_after=len(remaining)-len(set(remaining)),
                               failed_trim=len(failed), picture=sha("".join(v[0] for v in sequence).encode()),
                               sound=sha("".join(v[1] for v in sequence).encode()),
                               text=sha("".join(v[2] for v in sequence).encode()), applied=False))
    check(len(affected) == 4 and counts["inside"] == counts["inside_signal"] == 146 and
          counts["inside_voice"] == counts["inside_pages"] == 71 and
          [(x["rule"], x["frame"]) for x in invalid] == [("CONTINUE", i) for i in range(472, 488)],
          "unexpected conflict or silent boundary")
    summary = dict(events=len(edits), edges=len(paths), cases=len(affected), still_first_watch=True,
                   files=len(files), impacts=dict(counts), previous_omissions=len(removed),
                   invalid_if_continued=len(invalid), media_changed=False, human_approved=False,
                   render_allowed=False, upload=False,
                   scope="Only the base. Beyond the cut, holding the last reached key and continuing are "
                         "alternatives. Do not retain earlier silence cuts without rechecking the picture.")
    return fam.stages.policy.outputs(summary, pins, FILES=files, FRAMES=changes, WINDOWS=windows, TRIALS=trials,
                                     CONFLICTS=invalid)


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
