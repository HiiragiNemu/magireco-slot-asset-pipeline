"""ac5102: measure source completeness under proposed shortcuts, not a mix or playback order."""
import argparse
from collections import Counter
from itertools import product
from pathlib import Path

import numpy as np

from . import audit_native416_pending_slot_clocks as slots
from .audit_final_media_history import check, sha

audio, geo, sel = slots.audio, slots.geo, slots.sel
OUT = "ac5102_content_closure_v461_20261216"
V459 = "C030575D6E5A891797795A723B7AAA90BADF6974B86013431244C9749512E7AE"


def measure(start, size, limit, others):
    """Conditional prefix: clip to parent and next accepted PLAY. Count neither side of a tie."""
    check(0 <= start < limit and size > 0 and all(0 <= when < limit for when in others),
          "play outside parent")
    bound = min(limit, start+size)
    if start in others:
        return "TIE_UNRESOLVED", 0
    later = min((t for t in others if t > start), default=limit)
    if later < bound:
        return "LATER_PLAY", later-start
    if start+size > limit:
        return "PARENT_END", limit-start
    return "FITS", size


def coverage(bindings, sources, events, collisions, tails):
    # v459 is an all-series scan. Join by event/request, not event or slot alone.
    local = [z for z in bindings if z["family"] == sel.F]
    sites = {(z["event"], z["request"]): z for z in local}
    check(len(sites) == len(local) and Counter(z["request"] for z in local) ==
          {q: int(s["sites"]) for q, s in sources.items()}, "ambiguous or incomplete placements")
    by_event = sel.grouped(local)
    check(set(by_event) == {e for e, row in events.items() if row["column"] != "7"},
          "missing visible event or invented stop-only placement")
    found, cuts, out = Counter(), Counter(), []
    for (e, q), z in sorted(sites.items()):
        ref = sources[q]
        check(z["bus"] in ("VOICE", "SE") and z["blocked"] == "False" and z["projected"] == z["nominal"]
              and z["source_sha256"] == ref["sha256"] and z["length"] == ref["samples"] and
              z["parent_frames"] == events[e]["frames"] and all(z[k] == ref[k] for k in
              ("slot", "origin", "sound_id", "bus")), "clock or identity mismatch")
        start, size, limit = int(z["projected"]), int(z["length"]), int(z["parent_frames"])*1600
        same = [v for v in by_event[e] if v["slot"] == z["slot"] and v["request"] != q]
        reason, span = measure(start, size, limit, [int(v["projected"]) for v in same])
        for v in same:
            t = int(v["projected"])
            if start < t < start+size or (t == start and int(q) < int(v["request"])):
                found[e, *sorted((q, v["request"]))] += 1
        tail = max(0, start+size-limit)
        if tail:
            cuts[e, q, tail] += 1
        out.append(dict(event=e, column=events[e]["column"], request=q, bus=z["bus"], slot=z["slot"],
                        start=start, samples=size, parent_end=limit, past_parent=tail, condition=reason,
                        prefix_under_test=span, missing_under_test=size-span, source_sha256=ref["sha256"],
                        pcm_sha256=ref["pcm_sha256"], render_allowed=False))
    expected = Counter((x["event"], *sorted((x["a_request"], x["b_request"])))
                       for x in collisions if x["family"] == sel.F)
    check(found == expected and cuts == Counter((x["event"], x["request"], int(x["tail_samples"]))
                                               for x in tails), "changed collision or tail inventory")
    return out


def summarize(places, refs, key):
    result = []
    for identity, hits in sorted(sel.grouped(places, key).items()):
        qs = sorted({z["request"] for z in hits}, key=int)
        pcm, n, last, bus = shared(hits, refs)
        best = max(x["prefix_under_test"] for x in hits)
        check(0 <= best <= n and 0 <= last < n, "invalid PCM range")
        result.append(dict(identity=identity, bus=bus, requests="|".join(qs), pcm_sha256=pcm,
                           occurrences=len(hits), samples=n, best_prefix=best, uncovered=n-best,
                           last_peak_ge_1e_4=last, peak_in_uncovered=last >= best,
                           fits_without_tie_or_cut=best == n,
                           best_sites="|".join(x["event"]+":"+x["request"] for x in hits
                                               if x["prefix_under_test"] == best),
                           transfer_approved=False))
    return result


def shared(hits, refs):
    values = {(z["pcm_sha256"], z["samples"], int(refs[z["request"]]["last_above_floor"]), z["bus"])
              for z in hits}
    check(len(values) == 1, "alias identity disagreement")
    return values.pop()


def button_scope(buttons, places):
    by_site = {(z["event"], z["request"]): z for z in places}
    groups = sel.grouped(buttons, "base_signature")
    kinds = {v[0] for v in audio.prompts.BUTTONS.values()}
    for g in groups.values():
        check(len(g) == 4 and {z["button"] for z in g} == kinds and len({z["frames"] for z in g}) == 1,
              "incomplete action")
    for x in buttons:
        v, s = (by_site[x["event"], x[k]] for k in ("voice_request", "se_request"))
        check(v["source_sha256"] == x["voice_sha256"] and (v["slot"], s["slot"]) == ("29", "25") and
              v["start"] == s["start"] == int(x["frame"])*1600 and v["condition"] == s["condition"] == "FITS",
              "unbound prompt")
    # Deliberately weak alternative: cover every isolated cue and non-prompt clock, not every pairing.
    # Enumerate 3^4 possibilities per speaker; no sequence or preferred edit is emitted.
    caps = []
    for speaker, group in sorted(sel.grouped(buttons, "speaker_code").items()):
        choices = sel.grouped(group, "button")
        check(set(choices) == kinds and len({x["voice_request"] for x in group}) == 4 and all(
              len(g) == 3 and len({x["voice_request"] for x in g}) == 1 for g in choices.values()),
              "different prompt population")
        targets = {(x["base_signature"], x["body_clock"]) for x in group}
        valid = [{z["event"] for z in sample} for sample in product(*choices.values())
                 if {(z["base_signature"], z["body_clock"]) for z in sample} == targets]
        check(valid and len({(x["voice_request"], x["body_clock"], x["base_signature"]) for x in group}) == 12,
              "missing or repeated prompt context")
        caps.append(dict(speaker=speaker, actions=len({x["base_signature"] for x in group}),
                         action_clocks=len(targets), distinct_pairings=len(group), min_events_sources_only=4,
                         four_event_subsets=len(valid), required_in_all="|".join(sorted(set.intersection(*valid))),
                         full_context_coverage=False, remove_allowed=False))
    check(len({z["voice_request"] for z in buttons}) == len(caps)*4,
          "one prompt reused by multiple speakers")
    singles = []
    all_events = {z["event"] for z in places}
    keep = all_events-{z["event"] for z in buttons}
    for name in sorted(kinds):
        selected = keep | {x["event"] for x in buttons if x["button"] == name}
        seen = {z["request"] for z in places if z["event"] in selected}
        missed = [z for z in places if z["request"] not in seen]
        missed_q = {z["request"]: z["bus"] for z in missed}
        missed_pcm = {z["pcm_sha256"] for z in places}-{z["pcm_sha256"] for z in places if z["event"] in selected}
        singles.append(dict(keep_button=name, missing_voice=list(missed_q.values()).count("VOICE"),
                            missing_se=list(missed_q.values()).count("SE"), missing_pcm=len(missed_pcm),
                            requests="|".join(sorted(missed_q, key=int)), remove_allowed=False))
    return caps, singles


def challenge(rows, places, sources, pins):
    """What if col 2 ends exactly when col 4 starts? Falsification check only."""
    by_event = sel.grouped(places)
    signals, tests = {}, []
    for row in rows:
        check(row["traversal_proven"] == "False", "revisit row evidence")
        prep, action = row["col_2"], row["col_4"]
        if not prep:
            continue
        check(prep in by_event and action in by_event and
              all(v["column"] == "2" for v in by_event[prep]) and
              all(v["column"] == "4" for v in by_event[action]), "missing preparation or action")
        for x in by_event[prep]:
            if x["bus"] != "VOICE" or not x["past_parent"]:
                continue
            q = x["request"]
            nxt = [v for v in by_event[action] if v["slot"] == x["slot"]]
            first = min((v["start"] for v in nxt), default=None)
            left = max(0, x["past_parent"]-first) if first is not None else None
            level = None
            if left:
                if q not in signals:
                    ref = sources[q]
                    path = Path(ref["path"])
                    data = slots.base.ogg.exact(path, ref["sha256"], x["samples"])
                    check(sha(data) == ref["pcm_sha256"], "different voice PCM")
                    pins[str(path)] = ref["sha256"]
                    signals[q] = data
                energy = np.square(signals[q], dtype=np.float64)
                check(energy.sum() > 0, "silent voice")
                level = float(energy[-left:].sum()/energy.sum())
            tests.append(dict(row=row["row"], preparation=prep, action=action, request=q, slot=x["slot"],
                              tail=x["past_parent"], next_start=first,
                              next_request="|".join(v["request"] for v in nxt if v["start"] == first),
                              gap_needed_if_replaced=left, energy_after_if_replaced=level,
                              traversal_proven=False, delay_allowed=False))
    return tests


def build(root):
    pins = {}
    events, rows = geo.readback(root, pins, sel.OUT, audio.prompts.V452, ["EVENTS.csv", "ROWS.csv"])
    buttons, = geo.readback(root, pins, audio.prompts.OUT, audio.V453, ["BUTTONS.csv"])
    sources, tails = geo.readback(root, pins, audio.OUT, slots.V455, ["SOURCES.csv", "TAILS.csv"])
    bindings, collisions = geo.readback(root, pins, slots.OUT, V459, ["BINDINGS.csv", "COLLISIONS.csv"])
    refs = geo.keyed(sources, "request")
    places = coverage(bindings, refs, geo.keyed(events, "event"), collisions, tails)
    req, pcm = [summarize(places, refs, k) for k in ("request", "pcm_sha256")]
    tests = challenge(rows, places, refs, pins)
    caps, singles = button_scope(buttons, places)
    check(len(places) == 732 and len(req) == 163 and len(pcm) == 155 and len(tests) == 16 and
          len(caps) == 10 and len(buttons) == 120 and all((u["missing_voice"], u["missing_se"], u["missing_pcm"])
          == (30, 3, 33) for u in singles), "inventory changed")
    risk = [x for x in pcm if x["uncovered"]]
    affected = sorted(z["requests"] for z in risk if z["bus"] == "VOICE")
    check(affected == ["3581", "7064", "7840"] and {z["request"] for z in tests
          if z["gap_needed_if_replaced"]} == set(affected), "different voice gaps")
    summary = dict(events_with_sound=len({x["event"] for x in places}), placements=len(places),
                   requests=len(req), distinct_pcm=len(pcm), pcm_alias_sets=sum("|" in z["requests"] for z in pcm),
                   condition=Counter(z["condition"] for z in places), full_request_prefix=sum(
                       z["fits_without_tie_or_cut"] for z in req), full_pcm_prefix=len(pcm)-len(risk),
                   incomplete_pcm=Counter(z["bus"] for z in risk), voice_gaps=affected,
                   incomplete_with_peak=Counter(z["bus"] for z in risk if z["peak_in_uncovered"]),
                   tie_only=sorted(z["requests"] for z in risk if not z["best_prefix"]),
                   prep_rows_tested=len(tests), same_slot_conflict_if_immediate=sum(
                       bool(z["gap_needed_if_replaced"]) for z in tests),
                   distinct_button_contexts=len(buttons), source_only_button_minimum=sum(
                       z["min_events_sources_only"] for z in caps),
                   single_button_missing_pcm=33, render_allowed=False, human_approved=False, upload=False,
                   scope="Compare hypothetical truncation at parent end or next same-slot PLAY. Ties get no "
                         "coverage credit. No assertion of real mixer behavior, row transitions or trims. "
                         "Matching audio alone never authorizes deleting a visual or a prompt context.")
    return slots.base.policy.outputs(summary, pins, PLACEMENTS=places, REQUESTS=req, PCM=pcm, PREP_TO_ACTION=tests,
                                     PROMPT_LIMITS=caps, SINGLE_BUTTON_LOSSES=singles)


def run(root, mode):
    docs = build(root)
    slots.cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
