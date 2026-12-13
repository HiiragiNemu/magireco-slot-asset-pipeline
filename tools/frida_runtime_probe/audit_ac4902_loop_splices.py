"""Group 26: isolate the four silent SE overruns from real movie loops and unresolved button holds."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_branch_loop_delivery as loops
from .audit_final_media_history import check, sha

island, bc, mix, bg = loops.island, loops.bc, loops.mix, loops.bg
geo, ass, history, old, br = loops.geo, loops.ass, loops.history, loops.old, loops.br
F, SPF = "ac4902", 1600
OUT = "ac4902_loop_splices_v385_20261213"
V382 = "6D7C2499AD7B347CF8FAF4023D2FD7C0D074C994B653879DA15FFCB4B9232031"
SE = "4C92CE7C682BB779D057F6863F9BCDE8F4E618819B675A085D57F86CF2EF5450"
OVERRUN = {"ac4902_"+e for e in ("004", "020", "060", "061")}
TAILS = {"ac4902_025": 203, "ac4902_028": 184, "ac4902_032": 204}
CUTS = [(785, 798), (979, 992), (1777, 1790), (1971, 1984)]


def terminal(before, after, visual):
    """Inspect a graph replay, not a claim of byte equality with a lossy encode."""
    check(before.shape == after.shape and before.ndim == 2 and before.dtype == after.dtype == np.uint8
          and 2 <= visual <= len(after), "frame binding")
    a, b = after[visual-2:visual]
    check(np.array_equal(before[visual-1], a) and not np.array_equal(a, b)
          and np.all(before[visual:] == a) and np.all(after[visual:] == b), "terminal substitution drift")
    return dict(legacy=sha(a), ordinal=sha(b), last_mae=round(float(np.abs(a.astype(np.int16)-b).mean()), 6))


def replay(parts, units, clocks, pins):
    measured = []
    for e, part in parts.items():
        prior = units[e]
        paths, errors = [], set()
        for layer in part["layers"]:
            q = layer["source"]
            path = Path(q["path"])
            digest = history.link(pins, path, q["sha256"])
            clock = clocks[digest]
            check(clock["in_render"] == "True" and clock["color_alpha_clock"] == "MISSING_TICK_1"
                  and int(clock["frames"]) == q["frame_count"], "unexpected movie clock")
            paths.append(path)
            if int(clock["demux_errors"]):
                errors.add(path)
        graph = old.rebuild(26, part, parts)
        fixed = old.ordinal(graph, len(paths), 0)
        frames, visual = part["presentation_frames"], part["visual_frames"]
        check(sha(graph.encode()) == prior["old_graph_sha"] and sha(fixed.encode()) == prior["ordinal_graph_sha"]
              and frames == int(prior["frames"]), "wrong replay graph")
        before = old.render(paths, graph, frames, errors)
        after = old.render(paths, fixed, frames, errors)
        check(sha(before) == prior["old_yuv_sha"] and sha(after) == prior["ordinal_yuv_sha"],
              "unbound terminal image")
        measured.append(dict(unit=e, original_start=prior["start"], visual=visual, frames=frames,
                             padding=frames-visual, **terminal(before, after, visual)))
        del before, after
    check(len(measured) == 48 and sum(q["padding"] > 0 for q in measured) == 11 and
          sum(q["last_mae"] >= 2 for q in measured) == 13, "terminal scope")
    return measured


def zero_bits(samples):
    return samples.dtype == np.dtype("<f4") and not np.any(samples.view("u1"))


def zero_tail(source, mix_part, cue, start, parent):
    check((cue["unit"], cue["request"], cue["sound"], cue["source"], cue["bus"],
           cue["start"]-start, cue["end"]-start) ==
          (cue["event"], 1689, 8153, SE, "SE", 0, 194*SPF)
          and cue["event"] in OVERRUN and parent == 181, "not the exact scheduled SE")
    check(source.shape == (310401, 2) and mix_part.shape == (310400, 2) and
          np.isfinite(source).all() and np.isfinite(mix_part).all(), "wrong tail PCM")
    a, b = parent*SPF, len(mix_part)
    check(np.any(source[272959]) and zero_bits(source[272960:]) and zero_bits(mix_part[a:b])
          and zero_bits(source[b:]), "nonzero tail or changed source end")
    return dict(source_length=len(source), last_nonzero=272959, scheduled=b, keep=a, strip=b-a,
                stripped_sha=sha(mix_part[a:b]), raw_tail_sha=sha(source[a:b]), unscheduled=sha(source[b:]))


def relocate(x, lo, keep, new, *, caption=False):
    scale = 1 if caption else SPF
    a, b = x["start"]-lo*scale, x["end"]-lo*scale
    check(0 <= a < b and a < keep*scale, "misplaced cue")
    if b > keep*scale:
        check(not caption and x["unit"] in OVERRUN and x["request"] == 1689 and x["source"] == SE
              and x["bus"] == "SE" and x["sound"] == 8153 and (a, b, keep) == (0, 310400, 181),
              "uncertified overrun")
        b = keep*scale
    row = dict(x, start=new*scale+a, end=new*scale+b)
    if caption:
        row.update(start_cs=br.speech.cs_for_frame(row["start"]), end_cs=br.speech.cs_for_frame(row["end"]))
    return row


def propose(units, clips, pages, pcm, source, parts, parents, windows):
    """Reorder from original PCM, never cut AAC or infer a hold from a zero run."""
    digest = hashlib.sha256()
    rows, cuts, cues, subs, repeats = [], [], [], [], []
    cursor = 0
    for u in units:
        e, lo, hi = u["unit"], u["start_frame"], u["end_frame_exclusive"]
        part = parts[e]
        full, visual, keep = hi-lo, part["visual_frames"], parents[e]["presentation_frame_count"]
        piece = pcm[u["old_start"]*SPF:u["old_end"]*SPF]
        check(visual <= keep == part["event_global_visual_frames"] and
              full == part["presentation_frames"] and len(piece) == full*SPF and
              sha(piece) == u["pcm_sha256"], "unbound chapter")
        audio = [q for q in clips if q["unit"] == e]
        text = [q for q in pages if q["unit"] == e]
        if e in OVERRUN:
            check((visual, keep, full) == (176, 181, 194) and e in windows, "wrong parent")
            cue, = [q for q in audio if q["end"] > (lo+keep)*SPF]
            tail = zero_tail(source, piece, cue, lo*SPF, keep)
            cuts.append(dict(unit=e, first=lo+keep, end=hi, new_boundary=cursor+keep,
                             request=cue["request"], source=cue["source"], **tail))
        else:
            check(full == keep, "unapproved cut")
        if e in windows:
            w = windows[e]
            period = visual-int(w["loop"])
            check(w["disposition"] == "CLONE_INSTEAD_OF_LOOP" and
                  (int(w["first_pass_end"]), int(w["end"]), int(w["missing_loop"])) ==
                  (visual, keep, keep-visual) and {4048: 29, 4056: 60, 4076: 30}[int(w["asset"])] == period,
                  "wrong loop source or timing")
            repeats.append(dict(unit=e, asset=w["asset"], sha256=w["sha256"], period=period,
                                first=cursor+visual, end=cursor+keep, length=keep-visual,
                                last_source_frame=(keep-visual-1) % period))
        else:
            check(keep-visual == TAILS.get(e, 0), "unclassified tail")
        cues.extend(relocate(q, lo, keep, cursor) for q in audio)
        subs.extend(relocate(q, lo, keep, cursor, caption=True) for q in text)
        new = piece[:keep*SPF]
        digest.update(new)
        rows.append(dict(unit=e, event=e, old_start=u["old_start"], old_end=u["old_end"],
                         v379_start=lo, v379_end=hi, start_frame=cursor, end_frame_exclusive=cursor+keep,
                         visual_end=cursor+visual, pcm_sha256=sha(new), unresolved=TAILS.get(e, 0)))
        cursor += keep
    br.clock.grid(rows, 19027)
    check([(x["first"], x["end"]) for x in cuts] == CUTS and
          len(repeats) == 8 and sum(x["length"] for x in repeats) == 602 and
          sum(x["unresolved"] for x in rows) == 591, "unexpected cut map")
    check(len(cues) == len(clips) == 112 and len(subs) == len(pages) == 40 and
          all(x["end"] <= y["start"] for x, y in zip(subs, subs[1:])), "lost cue")
    return rows, cuts, cues, subs, repeats, digest.hexdigest().upper()


def routes(rows, route, refs):
    by_unit = geo.keyed(rows, "unit")
    pointers = []
    check(len(route["routes"]) == len(refs) == 70, "route count")
    for src, ref in zip(route["routes"], refs, strict=True):
        seq = src["canonical_presentation_sequence"]
        check(str(src["route_index"]) == ref["row"] and str(src["dirinfo_kind"]) == ref["kind"] and
              src["event_sequence"] == ref["events"].split(">") and seq == ref["bound_units"].split(">") and
              src["selector_raw_sequence"] == json.loads(ref["selectors"]) and
              ref["linear_after"] == "True" and not ref["deferred"], "route drift")
        prev = 0
        for j, (event, e) in enumerate(zip(src["event_sequence"], seq, strict=True)):
            q = by_unit[e]
            check(prev <= q["start_frame"], "route inversion")
            prev = q["end_frame_exclusive"]
            pointers.append(dict(kind=ref["kind"], row=ref["row"], index=j, event=event, unit=e,
                                 alias=event != e, start=q["start_frame"], end=prev))
    check(len({x["event"] for x in pointers}) == 64 and
          {x["unit"] for x in pointers} == set(by_unit), "incomplete pointer coverage")
    return pointers


def base(root, pins):
    a, b = geo.readback(root, pins, bc.rel.OUT, bc.V376, ["EDIT_PLAN.csv", "ROUTES.csv"])
    grid, refs = ([q for q in seq if q["family"] == F] for seq in (a, b))
    plan = geo.pinned(pins, mix.PLAN, mix.slots.V265)
    binary = Path(plan["binary"]["path"])
    history.link(pins, binary, plan["binary"]["sha256"])
    primary, index = ass.indexes(root, pins)
    _, _, evidence, _, scripts, chapters, parts, nodes = ass.evidence(primary, index, 26, pins)
    path = scripts["ja"].parent/"PRODUCTION_MANIFEST.json"
    doc = geo.pinned(pins, path, pins[str(path)])
    auth, route, vis = [ass.ref(pins, doc["inputs"][k+"_authority"]) for k in ("audio", "route", "visual")]
    certified, originals = mix.certify(26, auth, route, parts, binary, pins)
    source, = {Path(q["official_source"]["path"]) for q in auth["retained_audio_rows"] if q["request_id"] == 1689}
    history.link(pins, source, SE)
    raw = br.clock.audio(source)
    pages = ass.layout(26, evidence, chapters, parts, nodes, pins, {})
    for lang, path in scripts.items():
        ass.script_bytes(path, lang, pages)
    pcm, trace = mix.reproduce(26, root, plan, chapters, evidence, pins)
    units, clips, text, digest = mix.retime(chapters, grid, pcm, trace["cues"], pages)
    special = mix.verify_slots(trace, units, clips, text)
    mix.check_mix(26, units, clips, originals, special)
    family, button, *tables = geo.readback(root, pins, mix.OUT, island.V379, [
        "FAMILIES.csv", "BUTTON_TAILS.csv", "CHAPTERS.csv", "CUES.csv", "CAPTIONS.csv", "SLOT_WINDOWS.csv"])
    record, = [q for q in family if q["family"] == F]
    check(sha(pcm) == record["old_pcm"] and digest == record["proposed_pcm"], "wrong audio lineage")
    for rows, baseline in zip((units, clips, text, special), tables, strict=True):
        expected = [q for q in baseline if q["unit"].startswith(F+"_")]
        check(all({k: str(v) for k, v in q.items()} == {k: s[k] for k in q}
                  for q, s in zip(rows, expected, strict=True)), "bound grid drift")
    buttons = [q for q in button if q["group"] == "26"]
    check({q["unit"]: int(q["tail_frames"]) for q in buttons} == dict(TAILS, ac4902_023=0) and
          all(q["resolved_background"] == q["cut_permitted"] == "False" for q in buttons), "button authority")
    windows, measured = geo.readback(root, pins, loops.OUT, V382, ["WINDOWS.csv", "MEASURED.csv"])
    targets = geo.keyed([q for q in windows if q["group"] == "26"], "event")
    check(Counter((x["event"], x["edition"]) for x in measured if x["event"] in targets) ==
          Counter((e, lang) for e in targets for lang in ("ja", "zh", "none")), "missing media witness")
    for q in measured:
        if q["event"] in targets:
            history.link(pins, Path(q["path"]), q["file_sha256"])
    rows, cuts, cues, subs, repeats, new = propose(units, clips, text, pcm, raw, parts,
                                                   geo.keyed(vis["events"], "event"), targets)
    mix.check_mix(26, rows, cues, originals, special)
    pointers = routes(rows, route, refs)
    return (rows, cuts, cues, subs, repeats, new, pointers, certified), (parts, scripts, pcm, vis, buttons)


def audit(root):
    pins = {}
    (rows, cuts, cues, subs, repeats, new, pointers, certified), (parts, *_) = base(root, pins)
    units, clocks = geo.readback(root, pins, old.OUT, bg.states.V370, ["UNITS.csv", "SOURCE_CLOCKS.csv"])
    ends = replay(parts, geo.keyed([x for x in units if x["family"] == F], "unit"),
                  geo.keyed(clocks, "sha256"), pins)
    peak = max(ends, key=lambda x: x["last_mae"])
    summary = dict(group=26, family=F, routes=70, positions=len(pointers), events=len(certified),
                   aliases=sum(q["alias"] for q in certified), chapters=len(rows), old_frames=19079,
                   parent_limited=19027, pcm_sha256=new, last_frame_substitutions=len(ends),
                   terminal_mae_ge2=sum(q["last_mae"] >= 2 for q in ends), peak_event=peak["unit"],
                   peak_yuv_mae=peak["last_mae"], loop_frames=sum(q["length"] for q in repeats),
                   se_zero_scheduled_frames=sum(q["strip"] for q in cuts)//SPF, button_hold_unresolved=591,
                   voice=sum(q["bus"] == "VOICE" for q in cues), se=sum(q["bus"] == "SE" for q in cues),
                   captions=len(subs), approved=False, review_changes=0, media_changes=0,
                   state="SPLICE_MODEL_ONLY", measured="pre-encode replay, not decoded MP4 byte equality")
    return br.speech.previous.policy.outputs(summary, pins, CUTS=cuts, CHAPTERS=rows, LOOPS=repeats,
                                              CUES=cues, CAPTIONS=subs, TERMINALS=ends, POSITIONS=pointers)


def run(root, mode):
    out = audit(root)
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "audit drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
