"""Enumerate contiguous 416 picture and audio spans, including blocks, never individual releases."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
from pathlib import Path

from . import audit_ac2202_caption_trial as caption
from .audit_final_media_history import check, sha

edl = caption.edl
geo, fam, stage, SPF = edl.geo, edl.fam, edl.stage, edl.SPF
OUT = "native416_contiguous_plans_v604_20261217"


def group(rows, field="event"):
    groups = defaultdict(list)
    for z in rows:
        groups[z[field]].append(z)
    return groups


def screen(z, layers, hosts, bindings, sites):
    if z["issues"] not in ("TAIL_POLICY", "CHECK_COMPOSITION_AND_UNIQUENESS"):
        return "OTHER_ISSUE"
    if any(not q["first"] or not q["end"] for q in layers):
        return "UNBOUND_INTERVAL"
    if int(z["other_size"]) or any((q["width"], q["height"]) != ("416", "232") for q in layers):
        return "MIXED_SIZE"
    visual = [h for h in hosts if int(h["layers"])]
    if len(visual) != 1:
        return "HOST_COUNT"
    a, = visual
    if int(a["start"]) or a["status"] != "STRUCTURAL_KEY" or a["frames"] != z["primary_frames"]:
        return "CLOCK"
    if any(y["blend"] != "0" or y["opacity"] != "1.0" or y["source_frames"] != y["layout_frames"]
           or json.loads(y["xy"]) != [512, 288] for y in layers):
        return "GEOMETRY"
    if any(y["non_movie"] for y in hosts):
        return "EXTRA_LAYER"
    if any(y["blocked"] != "False" or y["nominal"] != y["projected"] or
           y["bus"] not in ("VOICE", "SE") for y in bindings):
        return "SOUND"
    if len(bindings) != len(sites) or not sites:
        return "NO_COMPLETE_CUE_SET"
    if len(layers) != int(a["layers"]) or not layers or [int(y["first"]) for y in layers]+[int(a["frames"])] != [0]+[int(y["end"]) for y in layers]:
        return "GAP_OR_OVERLAP"
    if int(z["outside"]) and (not int(a["loop"]) or int(a["loop"]) != int(layers[-1]["first"])
                              or not layers[-1]["source"].lower().endswith("lp")):
        return "NO_BOUND_REPEAT"
    return "PLANNED"


def overlap(a, b):
    if a["slot"] != b["slot"]:
        return 0
    return max(0, min(a["end"], b["end"])-max(a["start"], b["start"]))


def sound(z, cue, bindings, hosts, captions, sources):
    a = bindings[cue["request"]]
    role, event = a["bus"], z["event"]
    start, n = int(a["nominal"]), int(a["length"])
    ref = sources[a["source_sha256"]]
    check(n == int(cue["samples"]) == int(ref["eos"]) and n > 0 and
          start == int(cue["start_sample"]) >= 0 and start+n == int(cue["end_sample"])
          and a["source_sha256"] == cue["sha256"] and a["origin"] == cue["origin"] and
          a["sound_id"] == cue["sound_id"] and a["host"] == cue["host"] and
          a["delay"] == "0" and cue["bus"] == role and cue["parent_frames"] == z["primary_frames"],
          "source grid")
    if a["origin"] == "primary":
        h = hosts[a["host"]]
        check(cue["clock"] == "parent_frame" and h["calls"] == "1" and
              h["sha256"] == cue["host_sha256"] and h["key_offset"] == cue["key_offset"]
              and int(h["start"]) == int(cue["parent_frame"]) and int(h["start"])*SPF == start,
              "unbound child clock")
    else:
        check(a["origin"] == "event" and cue["clock"] == "event_ms" and role == "SE"
              and start == 0 and not cue["host"], "unexpected direct command")
    page = ""
    if role == "VOICE":
        v = captions[a["host"]]
        check(v["request"] == a["request"] and v["sha256"] == cue["host_sha256"] and
              v["key_offset"] == cue["key_offset"] and start == int(v["first"])*SPF, "page/voice mismatch")
        page = v["origin"]
    return dict(event=event, request=a["request"], bus=role, slot=a["slot"], origin=a["origin"],
                host=a["host"], parent=cue["cut_sha256"], key_offset=cue["key_offset"],
                start=start, end=start+n, source=ref["sha256"], play_count=1, caption_basis=page)


def sequence(event, layers, visual, sources, stop):
    cut = int(visual["frames"])
    check(all(q["host"] == visual["host"] and q["role"] == "primary" and
              q["cut_offset"] == "0" and q["cut_frames"] == visual["frames"] and
              q["source"] == q["authored"] and q["status"] == "STRUCTURAL_KEY"
              and (q["width"], q["height"]) == ("416", "232") for q in layers), "visual identity")
    todo = [(q, int(q["source_frames"])) for q in layers]
    if stop > cut*SPF:
        check(visual["flags"] == "[0, 3, 1]", "no loop flags")
        _, spans = edl.plan(int(layers[-1]["first"]), cut, stop, int(visual["loop"]))
        todo.extend((layers[-1], end-first) for first, end in spans[2:])
    cursor, out = 0, []
    for i, (q, size) in enumerate(todo):
        s = sources[q["identity"]]
        check(s["name"] == q["source"] and int(s["frames"]) == int(q["end"])-int(q["first"])
              == int(q["source_frames"]) >= size > 0 and
              (i >= len(layers) or cursor == int(q["first"])), "movie extent or source")
        out.append(dict(event=event, first=cursor, end=cursor+size, identity=q["identity"],
                        name=s["name"], raw_sha256=s["raw_sha256"], local_first=0, local_end=size,
                        replay=i >= len(layers), retrigger_audio=False))
        cursor += size
    check(cursor == max(cut, (stop+SPF-1)//SPF), "truncated audio")
    return out


def build(root):
    pins = {}
    basis, events, selectors = geo.readback(root, pins, *edl.V493, ["FAMILIES.csv", "EVENTS.csv", "SELECTORS.csv"])
    stream, = geo.readback(root, pins, stage.mana.OUT, stage.V500, ["SOURCES.csv"])
    layers, hosts = [group(v) for v in geo.readback(root, pins, *stage.clocks.V320, ["LAYERS.csv", "HOSTS.csv"])]
    bindings, = geo.readback(root, pins, *edl.bank.previous.V459, ["BINDINGS.csv"])
    sites, = geo.readback(root, pins, *edl.prior.V445, ["AUDIO_SITES.csv"])
    pages, = geo.readback(root, pins, *caption.V472, ["SITES.csv"])
    records, = geo.readback(root, pins, stage.slot.pairs.matrix.CMD, stage.slot.pairs.matrix.V454, ["EVENTS.csv"])
    source = geo.keyed(stream, "identity")
    cmd = geo.keyed(records, "event")
    captures = {z["sha256"]: z for z in edl.buffers.clocks(root, pins).values()}
    voices, sounds, words = group(bindings), group(sites), group(pages)
    references = Counter()
    for path in selectors:
        for cell in path["assignments"].split("|"):
            _, name = cell.split(":")
            references[name] += 1
    check(references.total() == 10825 and len(events) == len(references) == 2966 and
          set(references) == {z["event"] for z in events}, "selector scope")
    grid, cues, plans, errors = [], [], [], []
    for z in events:
        event = z["event"]
        records = sorted(layers[event], key=lambda q: int(q["first"] or -1))
        slots, sites = voices[event], sounds[event]
        status = screen(z, records, hosts[event], slots, sites)
        base = dict(event=event, family=z["family"], routes=references[event], prior=z["issues"],
                    condition=status, references=int(z["references"]), unresolved_overlap=0,
                    text_without_call=0, frame_count=0, extra_frames=0, render_allowed=False)
        grid.append(base)
        if status != "PLANNED":
            continue
        members = geo.keyed(hosts[event], "host")
        picture, = [v for v in members.values() if int(v["layers"])]
        check(cmd[event]["stops"] == cmd[event]["other_ops"] == "0" and not cmd[event]["other_ctrl_hex"]
              and not z["control"] and all(h["role"] == "primary" and h["status"] == "STRUCTURAL_KEY"
              and h["layout_delta"] == "0" and h["key_offset"] for h in members.values()), "extra command")
        titles = geo.keyed(words[event], "host")
        by_id = geo.keyed(slots, "request")
        check(set(by_id) == set(geo.keyed(sites, "request")), "lost leaf")
        interval = [sound(z, c, by_id, members, titles, captures) for c in sites]
        cues.extend(interval)
        active = sequence(event, records, picture, source, max(t["end"] for t in interval))
        plans.extend(active)
        for a, b in combinations(interval, 2):
            clash = overlap(a, b)
            if clash:
                errors.append(dict(event=event, slot=a["slot"], a=a["request"], b=b["request"],
                                   overlap=clash, simultaneous=a["start"] == b["start"], mix_allowed=False))
                base["unresolved_overlap"] += 1
        base["text_without_call"] = sum(not q["request"] for q in titles.values())
        base["frame_count"] = active[-1]["end"]
        base["extra_frames"] = base["frame_count"]-int(z["primary_frames"])
    cuts = [z for z in grid if z["condition"] == "PLANNED"]
    check(len(cuts) == 169 and len(cues) == 303 and sum(bool(x["extra_frames"]) for x in cuts) == 104
          and {q["event"] for q in errors} == {"ac0402_006", "ac5102_046"}
          and [z["event"] for z in cuts if z["text_without_call"]] == ["ac0201_043"], "screen changed")
    old, = geo.readback(root, pins, edl.OUT, caption.V601, ["SPANS.csv"])
    check([(z["event"], z["identity"], z["local_end"]) for z in plans if z["event"].startswith("ac2202_")] ==
          [(z["event"], z["plane"], int(z["local_end"])) for z in old], "v601 comparison")
    by_family = group(grid, "family")
    summary_rows = []
    for f in basis:
        all_events = by_family[f["family"]]
        relevant = [e for e in all_events if e["references"]]
        subset = [e for e in all_events if e["condition"] == "PLANNED"]
        check(len(all_events) == int(f["events"]) and len(relevant) >= len(subset), "family coverage")
        summary_rows.append(dict(family=f["family"], state=f["state"], all_events=len(all_events),
                                 with_416=len(relevant), planned=len(subset), other_416=len(relevant)-len(subset),
                                 visits=sum(q["routes"] for q in subset),
                                 same_slot=sum(q["unresolved_overlap"] for q in subset),
                                 extra_text=sum(q["text_without_call"] for q in subset), approved=False))
    result = dict(families=len(summary_rows), events=len(grid), screened=len(cuts),
                  families_with_plan=sum(bool(f["planned"]) for f in summary_rows),
                  all_416_refs_planned=[f["family"] for f in summary_rows if f["planned"] and not f["other_416"]],
                  visits=sum(f["visits"] for f in summary_rows), projected_loops=104,
                  pictures=len({q["identity"] for q in plans}), mixed_boundaries=len(errors),
                  voice_sites=sum(q["bus"] == "VOICE" for q in cues), sounds=len(cues),
                  distinct_sounds=len({q["source"] for q in cues}), conditions=dict(Counter(z["condition"] for z in grid)),
                  render_allowed=False, media_changed=False, human_approved=False, upload=False,
                  scope="Local intervals only, not assembled films. Preserve row and result boundaries. "
                        "A plan does not bind opacity, speech wording, repeats, routing or exit policy.")
    return fam.stages.policy.outputs(result, pins, FAMILIES=summary_rows, EVENTS=grid,
                                     AUDIO=cues, SPANS=plans, SLOT_OVERLAPS=errors)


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
