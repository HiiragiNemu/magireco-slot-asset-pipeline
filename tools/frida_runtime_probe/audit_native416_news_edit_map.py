"""Lossless source map for a single-body ac7205 edit. No rendering or changes to review status."""
import argparse
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path

from . import audit_native416_news_caption_edges as captions
from .audit_final_media_history import check, sha

geo, fam, stages, clocks = captions.geo, captions.fam, captions.stages, captions.clocks
sound, SPF, INTRO = captions.sound, captions.SPF, clocks.INTRO
OUT = "native416_news_edit_map_v570_20261216"
V569 = "221DB2FE3945AE3CD608ACBFDDFA1875F49D380C932561291D549FCE04FEDBEA"
HISTORY = ("held_tuple", "aligned_tuple")


def visual_map(trace, old, chapters, aliases, lead=20):
    """Cover every input frame once; sharing an output does not silently merge its sound."""
    events = defaultdict(list)
    for i, t in enumerate(trace):
        seq = events[t["event"]]
        check(int(t["prior_frame"]) == i and int(t["frame"]) == len(seq), "unbound ordinal")
        seq.append(tuple(t[k] for k in HISTORY))
    check(list(old) == list(events) and list(chapters) == [e for e in old if e not in aliases]
          and len(set(aliases.values())) == len(aliases) and set(aliases) <= old.keys()
          and set(aliases.values()) <= chapters.keys() and INTRO in chapters, "chapter coverage")
    originals = destinations = 0
    links, active = [], set()
    for e, prior in old.items():
        check(prior["start_frame"] == originals and prior["end_frame_exclusive"] == originals+len(events[e]),
              "source chapters not contiguous")
        originals = prior["end_frame_exclusive"]
        if e not in aliases:
            ch = chapters[e]
            check(int(ch["start_frame"]) == destinations and
                  int(ch["end_frame_exclusive"]) == destinations+len(events[e]), "projected interval")
            # Identify content by the actual source-plane hashes, not the chapter labels.
            part = {x[1] for x in events[e]}
            check(not active.intersection(part), "unexplained cross-chapter duplication")
            active.update(part)
            destinations = int(ch["end_frame_exclusive"])
        pieces = [(e, 0, len(events[e]), "KEEP")] if e not in aliases else [
            (INTRO, 0, lead, "SHARED_PICTURE_NOT_CLOCK"), (aliases[e], lead, len(events[e]), "SHARED_BODY")]
        for unit, a, b, mode in pieces:
            target = int(chapters[unit]["start_frame"])
            check(0 <= a < b <= len(events[e]) and
                  (mode == "SHARED_PICTURE_NOT_CLOCK" or b-a == len(events[unit]))
                  and events[e][a:b] == events[unit][:b-a], "picture or interval differs")
            links.append(dict(original=e, unit=unit, role=mode, start=prior["start_frame"]+a,
                              end=prior["start_frame"]+b, out=target, stop=target+b-a,
                              aligned_sha=sha("".join(h for _, h in events[e][a:b]).encode()),
                              continuous_sound=mode == "KEEP"))
    check(sum(z["end"]-z["start"] for z in links) == originals and
          sum(z["stop"]-z["out"] for z in links if z["role"] == "KEEP") == destinations,
          "loss of original duration")
    return links, len(active)


def ab_units(aliases):
    """Choose one complete original chapter per shared body; never concatenate sound layers."""
    for choices in product((False, True), repeat=len(aliases)):
        selection = {b: a if use else b for (a, b), use in zip(aliases.items(), choices, strict=True)}
        yield "".join("E" if s else "D" for s in choices), selection


def variants(aliases, chapters, routes, calls):
    """These include negative controls with repeated openings, not candidate deliverables."""
    signatures = {(x["bus"], x["request"], x["sha256"]) for x in calls}
    check(all(k in ("VOICE", "SE") for k, _, _ in signatures), "unknown soundtrack")
    voices = {h for k, _, h in signatures if k == "VOICE"}
    results = []
    for label, selection in ab_units(aliases):
        chosen = [selection.get(e, e) for e in chapters]
        check(len(set(chosen)) == len(chapters), "overlapping selection")
        kept = [v for v in calls if v["unit"] in chosen]
        check({(x["bus"], x["request"], x["sha256"]) for x in kept} == signatures and
              Counter(v["sha256"] for v in kept if v["bus"] == "VOICE") == Counter(voices),
              "uncovered source or repeated voice")
        extra = 20*label.count("E")
        frames = sum(int(t["end_frame_exclusive"])-int(t["start_frame"]) for t in chapters.values())+extra
        full = [x for x in routes if set(x["retained"].split("|")) <= set(chosen)]
        results.append(dict(option=label, units="|".join(chosen), frames=frames, cues=len(kept),
                            lead_uses=sum(v["request"] == "10390" for v in kept), repeated_intro=extra,
                            same_events_rows=len(full), other_mixes=len(routes)-len(full),
                            same_events_no_terminal=sum(z["terminal_deferred"] == "False" for z in full),
                            voices=len(voices), sources=len(signatures), eligible_as_picture_map=extra == 0,
                            native_playback=False, render_allowed=False))
    return results


def route_map(routes, chapters, aliases, nodes):
    order = {e: i for i, e in enumerate(chapters)}
    check(len(order) == len(chapters), "duplicate chapter")
    consumed = set()
    result = []
    for row in routes:
        key = row["row"]
        source = row["retained"].split("|")
        check(row["native"].split("|") == source+([clocks.DEFER] if row["terminal_deferred"] == "True" else [])
              and clocks.DEFER not in source, "terminal drift")
        projected = [u for e in source for u in ([INTRO, aliases[e]] if e in aliases else [e])]
        check(all(u in order for u in projected) and [order[u] for u in projected] ==
              sorted({order[u] for u in projected}), "missing or reversed unit")
        for i, e in enumerate(source):
            ref = nodes[key, str(i)]
            check(ref["native"] == row["native"] and ref["event"] == e and
                  ref["projection"] == "|".join(projected) and (ref["mode"] == "EMBEDDED") == (e in aliases)
                  and (key, str(i)) not in consumed, "unbound branch")
            consumed.add((key, str(i)))
        extra = [e for e in source if e in aliases]
        check(len(extra) <= 1, "ambiguous mix")
        result.append(dict(row=key, native=row["native"], selectors=row["selectors"],
                           projected="|".join(projected), required_alt=extra[0] if extra else "",
                           deferred_512=row["terminal_deferred"], natural_playback=False))
    check(consumed == nodes.keys(), "missing selector records")
    return result


def map_call(cue, old, chapters, aliases, paired):
    e, q = cue["unit"], cue["request"]
    check(cue["bus"] in ("VOICE", "SE") and q != "226" and
          cue["destination_sample"] == old[e]["start_frame"]*SPF+cue["start_sample"] and
          0 <= cue["start_sample"] < cue["start_sample"]+cue["samples"] <=
          (old[e]["end_frame_exclusive"]-old[e]["start_frame"])*SPF, "bus or cue extent")
    unit = aliases.get(e, e)
    # The entire pre-roll remains on the embedded clock; it must never be pasted over a prior chapter.
    target = INTRO if e in aliases and q == "10390" else unit
    ref = paired[target, q]
    check(cue["sha256"] == ref["sha256"] and cue["bus"] == ref["bus"], "source changed")
    origin = cue["start_sample"]-(20*SPF if e in aliases else 0)
    delta = origin-ref["start_sample"]
    if e not in aliases:
        mode = "PRIMARY"
    elif q == "10390":
        mode = "INTRO_ACROSS_BODY"
    elif cue["bus"] == "VOICE":
        check(delta == 0 and cue["samples"] == ref["samples"], "unaligned voice")
        mode = "SHARED_VOICE"
    else:
        check(delta != 0, "effect needs reclassification")
        mode = "ALTERNATE_CLOCK"
    check(mode not in ("PRIMARY", "SHARED_VOICE") or delta == 0, "changed primary clock")
    dest = int(chapters[target]["start_frame"])*SPF+ref["start_sample"]
    check(dest+ref["samples"] <= int(chapters[target]["end_frame_exclusive"])*SPF, "reference crosses cut")
    return dict(original=e, unit=unit, representative=target, request=q, bus=cue["bus"], sha256=cue["sha256"],
                role=mode, old_sample=cue["destination_sample"], old_length=cue["samples"], body_relative=origin,
                primary_sample=dest, primary_length=ref["samples"], delta=delta,
                emit=mode == "PRIMARY", stack_allowed=False)


def build(root):
    pins = {}
    files, _, mix = sound.binding(root, pins)
    prior_files, pages, pairs = geo.readback(root, pins, captions.OUT, V569,
                                             ["FILES.csv", "PAGES.csv", "PAIRS.csv"])
    trace, = geo.readback(root, pins, sound.bounds.prior.OUT, sound.bounds.V566, ["TRACE.csv"])
    layout, expected = geo.readback(root, pins, *clocks.V440, ["CHAPTERS.csv", "AUDIO.csv"])
    routes, = geo.readback(root, pins, *clocks.V365, ["ROUTES.csv"])
    visits, refs, excluded = geo.readback(root, pins, clocks.OUT, sound.terminal.V562,
                                         ["NODES.csv", "REFERENCES.csv", "EXCLUDED.csv"])
    old = geo.keyed(mix["chapters"], "event")
    chapters = geo.keyed(layout, "event")
    aliases = {z["prefixed"]: z["direct"] for z in pairs}
    check(prior_files == files and len(aliases) == len(pairs) == 4 and len(pages) == 9
          and all(z["same_voice"] == z["same_text"] == "True" and z["drop_allowed"] == "False"
                  for z in pairs), "input drift")
    links, unique = visual_map(trace, old, chapters, aliases)
    variants_table = variants(aliases, chapters, routes, mix["cues"])
    direct, = [z for z in variants_table if z["eligible_as_picture_map"]]
    check(len(variants_table) == 16 and (direct["frames"], direct["lead_uses"], direct["sources"],
          direct["voices"], direct["cues"], direct["other_mixes"]) == (3125, 1, 17, 5, 28, 56), "variant grid")
    coverage = route_map(routes, chapters, aliases, {(z["row"], z["position"]): z for z in visits})
    cues = {(z["unit"], z["request"]): z for z in mix["cues"]}
    check(len(cues) == len(mix["cues"]) == 41, "ambiguous occurrence")
    mapping = [map_call(v, old, chapters, aliases, cues) for v in mix["cues"]]
    binding = {(z["original"], z["request"]): z for z in mapping}
    for ref in expected:
        t = binding[ref["event"], ref["request"]]
        check((t["old_sample"], t["old_length"], t["sha256"]) ==
              (int(ref["old_sample"]), int(ref["old_length"]), ref["sha256"]) and
              ref["proposed_sample"] == (str(t["primary_sample"]) if t["emit"] else ""), "EDL drift")
    positions = []
    for z in refs:
        t = binding[z["event"], z["request"]]
        check(t["sha256"] == z["sha256"] and t["bus"] == z["bus"] and t["old_length"] == int(z["old_kept"]),
              "different native cue")
        positions.append(dict(row=z["row"], position=z["position"], selector=z["selector"],
                              event=t["original"], request=t["request"], role=t["role"],
                              successor=z["successor"], onset_from_body=t["body_relative"],
                              tail_class=z["kind"], tail_samples=z["outside"], game_stop_known=False))
    roles = Counter(z["role"] for z in mapping)
    check(roles == {"PRIMARY": 28, "SHARED_VOICE": 4, "INTRO_ACROSS_BODY": 4, "ALTERNATE_CLOCK": 5}
          and len(positions) == 466 and len(excluded) == 18 and all(x["request"] == "226"
          and x["status"] == "EXCLUDE_BGM" for x in excluded), "lost cue or unverified music")
    check(len(trace) == 3827 and unique == 2918 and len(coverage) == 98 and len(visits) == 278
          and len({z["projected"] for z in coverage}) == 58 and
          sum(z["deferred_512"] == "True" for z in coverage) == 40, "route count")
    result = dict(group=1, old_frames=len(trace), projected_frames=direct["frames"], unique_pairs=unique,
                  removed_if_selected=len(trace)-direct["frames"], reused_bodies=len(aliases), variants=16,
                  units=len(chapters), original_chapters=len(old), positions=Counter(x["role"] for x in positions),
                  roles=roles, routes=len(coverage), separate_terminal=40, projected_paths=58,
                  picture_only_choice=direct["option"], independent_mix_contexts=4, bgm_refs_excluded=len(excluded),
                  still_held=True, render_allowed=False, human_approved=False, upload=False,
                  scope="17-unit editorial map only. Embedded audio starts before its corresponding direct body. "
                        "A reference to a represented source is not an instruction to mix it again.")
    return stages.policy.outputs(result, pins, CHAPTERS=layout, MAP=links, OPTIONS=variants_table, TRACKS=mapping,
                                 ROUTES=coverage, POSITIONS=positions, EXCLUDED=excluded, FILES=files)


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
