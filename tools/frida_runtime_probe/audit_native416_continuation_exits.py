"""Audit continuation cut spill and the 22 ac0917 handoffs. Preserve the editorial control."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_native416_event_commands as commands
from . import audit_native416_page_continuations as pages
from .audit_final_media_history import check, sha

fam, geo, grid, SPF = pages.fam, pages.geo, pages.grid, pages.SPF
edl, stage = grid.edl, grid.stage
OUT = "native416_continuation_exits_v609_20261217"
V367 = ("native416_ac0917_prefixes_v367_20261213", "284576ED5CA523BD77E1F678D348A74A8D2F55D9FD0F33C63D9C567D548B8C7A")
V373 = ("native416_ac0917_editorial_control_v373_20261213",
        "4DCD22E997DF7C494823AB0E870BD0639BA4573FF5C834A29C49743CEBFB2EDB")
V478 = ("native416_held_audio_eos_v478_20261216", "D0EFD31248266A296E0A52228EB8F3BFD5D8B89922AE06E90FE6C58FB11A7C18")
V494 = ("native416_pending_tail_energy_v494_20261216",
        "935EBCB8CC4D362CE91A93BD24D453762144EB373C3B3243696313B0CA55FE2A")
V605 = (pages.OUT, "A679BD9F969BF6255A0D36AF08E3CCBBE03A8E550A7117B1781DF20F015BC4E4")
HEAD = "ac0917_001"
OTHER = "ac0504_015"


def continuation(host, layers, first, stop):
    """Absolute event cursor; do not restart an already running loop at the parent's end."""
    period, anchor = int(host["frames"]), int(host["loop"])
    check(host["start"] == "0" and host["flags"] == "[0, 3, 1]" and 0 < anchor < period
          and 0 <= first < stop, "no declared cycle")
    refs = []
    for t in range(first, stop):
        clock = t if t < period else anchor+(t-anchor) % (period-anchor)
        found = [z for z in layers if int(z["first"]) <= clock < int(z["end"])]
        check(len(found) == 1, "unresolved backing")
        z, = found
        local = clock-int(z["first"])
        check(z["host"] == host["host"] and z["identity"].startswith("main:") and
              0 <= local < int(z["source_frames"]), "source outside bound host")
        refs.append((z["identity"], local))
    return refs


def compare_tail(w, source_start, cut):
    index = cut*SPF-source_start
    check(0 < index < len(w) and w.ndim == 2 and w.shape[1] == 2 and np.isfinite(w).all(), "source grid")
    tail = w[index:]
    active = np.any(tail != 0, axis=1)
    power = np.square(w.astype(np.float64))
    return dict(samples=len(tail), nonzero=int(active.sum()), peak=float(np.abs(tail).max()),
                sample_sha256=sha(tail), energy=float(power[index:].sum()/power.sum()) if active.any() else 0.0)


def hazard(parent_frames, end, next_voice, masks):
    check(parent_frames > 0 and end > 0 and next_voice >= 0, "missing boundary")
    check(any(z["operation"] == "STOP_MASK" and z["request"] == "75" and z["delay_ms"] == "0"
              and "8" in z["nominal_slots_1"].split("|") for z in masks), "no entry stop on voice slot")
    after = max(0, end-parent_frames*SPF)
    return dict(before_stop=after, after_next_start=max(0, after-next_voice),
                extra_before_trigger=(after+SPF-1)//SPF, actual_trigger_known=False)


def successors(rows, events, callbacks, ops, calls, head):
    columns = defaultdict(dict)
    for z in events:
        if z["family"] != "ac0917":
            continue
        for ref in z["selector_visits"].split("|"):
            kind, row, col = ref.split(":")
            check(kind == "42" and int(col) not in columns[row], "invalid route")
            columns[row][int(col)] = z["event"]
    out = []
    for z in rows:
        data = columns.pop(z["row"])
        seq = [data[i] for i in sorted(data)]
        check("|".join(seq) == z["source"] and seq.count(HEAD) == 1, "different route")
        target = seq[seq.index(HEAD)+1]
        entry, = [v for v in callbacks if v["event"] == target and v["bus"] == "VOICE"]
        q = entry["request"]
        line = calls[q]
        check(line["u32_00"] == "7" and line["u32_02"] == "1" and line["u32_03"] == "0"
              and line["u32_20"] == q and line["u32_05"] == "5" and entry["predicted_frame"] == 3,
              "different channel or delayed cue")
        limits = hazard(int(head["parent_frames"]), int(head["end"]), entry["predicted_frame"]*SPF, ops[target])
        out.append(dict(row=z["row"], parent=HEAD, successor=target, request=q, next_voice_frame=3, **limits))
    check(not columns and len(out) == 22 and len({z["successor"] for z in out}) == 7, "lost branch")
    return out


def restore_check(z, aliases, calls, subs, edits):
    event, q = z["event"], z["candidate"]
    keep = aliases[event]["long"] if event in aliases else event
    voice, = [v for v in calls if v["event"] == keep and v["request"] == q]
    base = int(edits[keep]["start_frame"])
    check(voice["bus"] == "VOICE" and voice["action"] == "FULL" and voice["sha256"] == z["source_sha256"]
          and int(voice["start"]) == base*SPF+int(z["start"]) and int(voice["end"]) == base*SPF+int(z["end"]),
          "truncated or replaced voice")
    views = [s for s in subs if s["event"] == keep and s["request"] == q]
    check(len(views) == 2 and all(s["retained"] == "True" for s in views)
          and int(views[-1]["new_start"]) == int(z["first"])+base and
          int(views[-1]["new_end"]) == base+(int(z["end"])+SPF-1)//SPF, "page did not follow source")
    if keep != event:
        old = [s for s in subs if s["event"] == event and s["request"] == q]
        check(len(old) == 2 and all(s["retained"] == "False" for s in old) and
              all(u[k] == w[k] for u, w in zip(old, views, strict=True)
                  for k in ("ja_sha256", "zh_sha256", "page")), "alias dropped a page")
    return keep, base


def build(root):
    pins = {}
    spill, = geo.readback(root, pins, *V605, ["CONTINUATIONS.csv"])
    selected = geo.keyed([z for z in spill if z["past_cut"] == "True"], "event")
    direct, = geo.readback(root, pins, *pages.V288, ["DIRECT.json"])
    req = Path(direct["inputs"]["requests"]["path"]).with_name("sound_request_struct_reqdata.csv")
    raw = geo.pinned(pins, req, commands.REQDATA)
    roles = geo.keyed([z for z in raw if z["request_id"] in {"6379", *map(str, range(5369, 5375))}], "request_id")
    ev, controls = geo.readback(root, pins, commands.OUT, stage.slot.pairs.matrix.V454, ["EVENTS.csv", "COMMANDS.csv"])
    ops = grid.group(controls)
    hosts, layers = [grid.group(z) for z in geo.readback(root, pins, *stage.clocks.V320, ["HOSTS.csv", "LAYERS.csv"])]
    pairs, = geo.readback(root, pins, *V367, ["PAIRS.csv"])
    paths, track, subs, cuts, sources = geo.readback(root, pins, *V373,
        ["ROUTES.csv", "TIMELINE.csv", "SUBTITLES.csv", "CUTS.csv", "SOURCES.csv"])
    edited, = geo.readback(root, pins, *V478, ["CALLS.csv"])
    tails, = geo.readback(root, pins, *V494, ["TAILS.csv"])
    scope, = geo.readback(root, pins, *pages.V483, ["FAMILY_SCOPE.csv"])
    state = geo.keyed(scope, "family")
    aliases, edits = geo.keyed(pairs, "short"), geo.keyed(cuts, "event")
    routes = successors(paths, ev, direct["callbacks"], ops, roles, selected[HEAD])
    clocks = {z["sha256"]: z for z in edl.buffers.clocks(root, pins).values()}
    readings, alternatives, cache = [], [], {}
    packs, db = geo.pictures(root, pins)
    old = geo.keyed(sources, "index")
    for e, item in selected.items():
        name, q, ref = item["family"], item["candidate"], item["source_sha256"]
        first, end, cut = int(item["start"]), int(item["end"]), int(item["parent_frames"])
        source, channel = direct["sources"][q], roles[q]
        check(channel["u32_00"] == "7" and channel["u32_02"] == "1" and channel["u32_03"] == "0"
              and channel["u32_20"] == q and channel["code_name"] == source["code"] and
              item["status"] == state[name]["status"] and item["status"] in ("HOLD", "AUDIENCE_CODE_AUDIT")
              and source["sha256"] == ref and source["samples"] == end-first, "scope or source")
        pcm = edl.buffers.source(pins, clocks[ref])
        evidence = compare_tail(pcm, first, cut)
        limit = (end+SPF-1)//SPF
        check(evidence["samples"] == evidence["nonzero"] == end-cut*SPF, "silent tail")
        if e == OTHER:
            gaps = [l["source"] for l in layers[e] if not l["identity"]]
            prior, = [t for t in tails if t["event"] == e and t["request"] == q]
            check(int(prior["tail_samples"]) == evidence["samples"] and prior["action"] == "NO_AUTO_TRIM"
                  and int(prior["blocks_ge_minus48"]) == 236 and
                  set(gaps) == {"ac8040_premia_EF_add", "ac8040_premia_EF_add_LP"}
                  and all("8" not in t["nominal_slots_1"].split("|") for t in ops[e]), "projector gap")
            keep, policy = "", "MISSING_TWO_ADDITIVE_LAYERS"
        else:
            keep, base = restore_check(item, aliases, edited, subs, edits)
            visual, = [h for h in hosts[e] if int(h["layers"])]
            refs = continuation(visual, layers[e], cut, limit)
            policy = "HOLD_VS_LOOP" if e == HEAD else "SHORT_RETAINED_IN_LONG" if e != keep else "SOURCE_EXTENSION"
            for pos, (asset, ix) in enumerate(refs, cut):
                previous = track[base+pos]
                index = asset.split(":")[1]
                row = db[asset]
                check(old[index]["sha256"] == row["raw_sha256"] and previous["event"] == keep and
                      int(previous["frame"]) == pos+base and int(previous["local"]) == pos, "old edit changed")
                if asset not in cache:
                    _, alpha, keys, _ = stage.hold.bounds.prior.channels.planes(
                        packs, dict(row, width=416, height=232), row["raw_sha256"])
                    check(alpha.min() == 255, "cannot compare a missing background")
                    cache[asset] = keys
                old_id, old_pos = previous["sources"].split(":")
                check(old_id == index, "different media")
                same = cache[asset][int(old_pos)] == cache[asset][ix]
                if e == HEAD:
                    check(previous["role"] == "EDITORIAL_HOLD" and old_pos == "6", "changed hold")
                else:
                    check(int(old_pos) == ix and same, "lost address")
                alternatives.append(dict(event=e, kept=keep, control_frame=base+pos, local=pos, asset=asset,
                                         control_local=old_pos, if_continued=ix, exact_picture_match=same,
                                         color_alpha=cache[asset][ix], applied=False))
        readings.append(dict(event=e, status=item["status"], request=q, parent_frames=cut,
                             first=int(item["first"]), key_end=int(item["key_end"]), end_sample=end, eos_frame=limit,
                             extra=limit-cut, **evidence, source_sha256=ref, control=keep, handling=policy,
                             actual_exit_known=False, trim_allowed=False))
    hold = [a for a in alternatives if a["event"] == HEAD]
    check(len(readings) == 5 and len(hold) == 65 and sum(not a["exact_picture_match"] for a in hold) == 64
          and all(z["before_stop"] == 102905 and z["after_next_start"] == 98105 for z in routes),
          "changed cut evidence")
    result = dict(spills=len(readings), events_in_control=4, rows=len(routes), next_events=len({z["successor"] for z in routes}),
                  stop_mask=75, slot=8, assumed_missing_if_cut=102905, earliest_intact_boundary=252,
                  hold=65, divergent=64, same_source_picture=1, cursor_first=hold[0]["if_continued"],
                  first_watch_delta=0, media_changed=False, human_approved=False, upload=False, render_allowed=False,
                  scope="Nominal choice handoff only, not a measured trigger. The internal control keeps full voices. "
                        "Compare a continued host against a hold without claiming that the host actually advances.")
    return fam.stages.policy.outputs(result, pins, TAILS=readings, HANDOFFS=routes, CURSORS=alternatives)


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
