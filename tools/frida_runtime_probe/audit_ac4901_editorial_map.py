"""Reconcile the full editable ac4901 movie timeline. Local chapters, not a live-session claim."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_ac4901_loop_phase as phase
from . import audit_ac4901_shutter_context as context
from . import audit_ac4902_editorial_map as shared
from .audit_final_media_history import check, sha

inv, geo, bc, br, bg = context.inv, context.geo, context.bc, context.br, context.bg
history, shutter = inv.history, context.shutter
F, SPF = inv.F, shutter.SPF
OUT = "ac4901_editorial_map_v393_20261213"
V388 = "2AAAD7E18A9123EDFD94C58A3EFB82EC7E895586C4BE341345A5E3224B85354F"
V392 = "55CB44466097895CABFF180009C3775BDBC39708BB1C59F89A9534E11A4D4AC6"
BUTTON = inv.lineage.BUTTON
FINAL = "ac4901_091@ac4901_090"
N = 17797


def visible(stacks, recipes, masks):
    """Ignore a lower film only behind a certified opaque full-screen shutter."""
    out = {}
    for e, seq in stacks.items():
        clean = []
        for stack, recipe in zip(seq, recipes[e], strict=True):
            start = 0
            for i, (key, j, blend, rect) in enumerate(stack):
                if key == 6974 or (key == 2417 and j in masks):
                    check(blend == 1 and rect == bg.CROP, "invalid occlusion")
                    start = i
            clean.append(recipe[start:])
        out[e] = clean
    return out


def guards(root, pins, clock, recipes):
    bounds, prior = geo.readback(root, pins, shutter.OUT, context.V391, ["MASKS.csv", "SUFFIXES.csv"])
    opaque = {int(x["frame"]) for x in bounds if not int(x["open_pixels"]) and not int(x["partially_open"])}
    variants, = geo.readback(root, pins, context.OUT, V392, ["WINDOWS.csv"])
    check(opaque == set(range(5, 21)) and len(variants) == 18 and
          all(x["phase_observed"] == "False" and x["fewest_ticks"] == "[0]" for x in variants), "phase drift")
    seq = visible(clock, recipes, opaque)
    check(sum(a != b for e in seq for a, b in zip(seq[e], recipes[e], strict=True)) == 2079, "occlusion drift")
    return seq, prior, variants


def spans(rows, cues, pages, pcm, seq, scenes):
    limits, signatures = {}, {}
    for q in rows:
        u, e = q["unit"], q["event"]
        n = q["end_frame_exclusive"] - q["start_frame"]
        a, b = q["old_start"], q["old_end"]
        check(n == len(seq[e]) == b-a and sha(pcm[a*SPF:b*SPF]) == q["pcm_sha256"], "wrong local PCM")
        limits[u] = shared.fences(q, cues, pages, scenes[e])
        check(0 <= limits[u] <= inv.BUTTONS.get(e, n), "clipped content")
        if e not in inv.BUTTONS:
            check(u == e and all(seq[e]), "empty chapter")
            continue
        active = inv.BUTTONS[e]
        check(all(seq[e][:active]) and not any(seq[e][active:]) and
              shared.splice.zero_bits(pcm[(a+active)*SPF:b*SPF]), "occupied button hold")
        start = q["start_frame"]
        audio = [(x["request"], x["sound"], x["source"], x["bus"], x["start"]-start*SPF, x["end"]-start*SPF)
                 for x in cues if x["unit"] == u]
        text = [(x["request"], x["ja"], x["zh"], x["recording"], x["start"]-start, x["end"]-start)
                for x in pages if x["unit"] == u]
        check(len(audio) == 2 and len(text) == 1 and [x[3] for x in audio] == ["SE", "VOICE"] and
              audio[1][0] == text[0][0] and text[0][3] == audio[1][2], "unclassified button")
        signatures[u] = bc.fingerprint([seq[e][:active], q["pcm_sha256"], audio, text])
    check(len(signatures) == 20 and len(set(signatures.values())) == 3 and
          sum(k.startswith(BUTTON+"@") for k in signatures) == 18 and
          all(h == signatures[FINAL] for u, h in signatures.items() if u.startswith(BUTTON+"@")),
          "changed isolated button")
    return limits, signatures


def trim(rows, seq, limits, pcm):
    """Choose a later matching suffix, then project each tick directly onto a surviving frame."""
    keep, destinations, proof, cuts = {}, {}, [], []
    by = geo.keyed(rows, "unit")
    for x in reversed(rows):
        u, e = x["unit"], x["event"]
        if e in inv.BUTTONS:
            keep[u] = 0 if e == BUTTON and u != FINAL else inv.BUTTONS[e]
            continue
        size = len(seq[e])
        choices = []
        for k in destinations:
            if len(seq[k]) == size:
                j = shared.common(seq[e], seq[k], limits[u], limits[k])
                if 0 < j < size:
                    choices.append((j, k))
        first, k = min(choices, default=(size, None))
        keep[u] = first
        destinations[u] = [u]*first
        if k is None:
            continue
        destinations[u].extend(destinations[k][first:])
        check(len(destinations[u]) == size, "missing frame destination")
        region = pcm[(x["old_start"]+first)*SPF:x["old_end"]*SPF]
        check(len(region) == (size-first)*SPF and shared.splice.zero_bits(region), "live payload")
        for i in range(first, size):
            v = destinations[u][i]
            y = by[v]
            a = (y["old_start"]+i)*SPF
            check(x["end_frame_exclusive"] <= y["start_frame"] and limits[v] <= i < keep[v] and
                  seq[e][i] == seq[v][i] and len(pcm[a:a+SPF]) == SPF and shared.splice.zero_bits(pcm[a:a+SPF]),
                  "non-retained, different or audible witness")
            proof.append(dict(unit=u, local=i, witness=v, peer_local=i, visible=bc.fingerprint(seq[e][i])))
        witnesses = list(dict.fromkeys(destinations[u][first:]))
        cuts.append(dict(unit=u, first=first, end=size, frames=size-first, witnesses=witnesses,
                         own_fence=limits[u], stack=bc.fingerprint(seq[e][first:]), pcm=sha(region)))
    return keep, cuts, proof


def caption_grid(cuts, cues, pages, scenes):
    voice = geo.keyed([x for x in cues if x["bus"] == "VOICE"], "unit")
    starts = {x["unit"]: x["start_frame"] for x in cuts}
    check({x["unit"] for x in pages} == set(voice) and len(pages) == len(voice) and
          all(x["end"] <= y["start"] for x, y in zip(pages, pages[1:])), "page grid")
    for p in pages:
        v = voice[p["unit"]]
        a, b = p["start"]-starts[p["unit"]], p["end"]-starts[p["unit"]]
        nodes = [n for n in scenes[p["event"]]["non_movie_text_z2d_nodes"] if n["node"].startswith("cap")]
        check(p["recording"] == v["source"] and p["request"] == v["request"] and
              v["start"] == p["start"]*SPF and v["end"] <= p["end"]*SPF, "voice diverged")
        if p["request"] == 8209:
            check(not nodes and p["event"] == "ac4901_094" and (a, b) == (0, 96), "unbound button caption")
        else:
            n, = nodes
            check(a == n["event_global_start_frame"] and b == n["event_global_end_frame_inclusive"]+1,
                  "source caption diverged")


def rebuild(rows, keeps, pcm, cues, pages, scenes):
    cuts, clips, text, chunks, origins = [], [], [], [], []
    cursor = 0
    for q in rows:
        u, e, start = q["unit"], q["event"], q["start_frame"]
        n = keeps[u]
        if n == 0:
            check(e == BUTTON and u != FINAL, "unmapped chapter")
            continue
        a = q["old_start"]*SPF
        piece = pcm[a:a+n*SPF]
        chunks.append(piece)
        cuts.append(dict(unit=u, event=e, old_start=q["old_start"], v379_start=start, start_frame=cursor,
                         end_frame_exclusive=cursor+n, samples=len(piece), pcm_sha256=sha(piece)))
        for dest, source, caption in ((clips, cues, False), (text, pages, True)):
            for x in source:
                if x["unit"] != u:
                    continue
                item = shared.splice.relocate(x, start, n, cursor, caption=caption)
                check(item["end"]-item["start"] == x["end"]-x["start"], "clipped payload")
                if not caption:
                    lo, hi = x["start"]-start*SPF, x["end"]-start*SPF
                    check(0 <= lo < hi <= n*SPF, "local samples")
                    origins.append(sha(pcm[a+lo:a+hi]))
                dest.append(item)
        cursor += n
    joined = np.concatenate(chunks)
    check(all(sha(joined[x["start"]:x["end"]]) == digest for x, digest in zip(clips, origins, strict=True)),
          "retimed cue does not match original mix")
    br.clock.grid(cuts, N)
    check(cursor == N and len(joined) == N*SPF and len(cuts) == len({x["event"] for x in cuts}) == 203 and
          Counter(x["bus"] for x in clips) == {"SE": 348, "VOICE": 39} and
          sum(x["end"]-x["start"] for x in text) == 1236, "changed movie scope")
    caption_grid(cuts, clips, text, scenes)
    return cuts, clips, text, joined


def project(cuts, positions, signatures, variants):
    by_unit = geo.keyed(cuts, "unit")
    mapped, buttons, last = [], [], defaultdict(int)
    risk = {x["row"]: x for x in variants}
    for x in positions:
        e, u, row = x["event"], x["unit"], x["row"]
        k = FINAL if e == BUTTON else u
        y = by_unit[k]
        check(last[row] <= y["start_frame"], "route inversion")
        last[row] = y["end_frame_exclusive"]
        if e in inv.BUTTONS:
            check(x["previous"] and x["following"] == "ac4901_092" and signatures[u] == signatures[k] and
                  (e != BUTTON or u == e+"@"+x["previous"]), "lost context")
            buttons.append(dict(row=row, previous=x["previous"], unit=u, event=e, movie=k, signature=signatures[u],
                                previous_verified=False, local_only=True))
        if e in inv.SHUTTERS:
            check(risk[row]["event"] == x["previous"] and risk[row]["following"] == e, "wrong shutter")
        mapped.append(dict(row=row, index=x["index"], event=e, previous=x["previous"], old_unit=u, chapter=k,
                           start=y["start_frame"], end=y["end_frame_exclusive"], local_only=True))
    check(len(mapped) == 720 and len(last) == 162 and len({x["event"] for x in mapped}) == 205 and
          {x["chapter"] for x in mapped} == set(by_unit) and len(buttons) == 54 and
          len({x["row"] for x in mapped if x["event"] in inv.SHUTTERS}) == len(risk) == 18,
          "lost position")
    return mapped, buttons


def bind_loops(root, pins, rows, kept, aliases, clock, seq):
    segments, = geo.readback(root, pins, phase.OUT, V388, ["SEGMENTS.csv"])
    before, after = geo.keyed(rows, "unit"), geo.keyed(kept, "unit")
    witness = {(x["unit"], x["local"]): x["witness"] for x in aliases}
    check(len(witness) == len(aliases), "duplicate alias key")
    spans = []
    for x in segments:
        u, source = x["unit"], int(x["source"])
        a, b = [int(x[k])-before[u]["old_start"] for k in ("first", "end")]
        check(0 < a < b <= len(seq[u]) and int(x["count"]) == b-a <= int(x["period"]) and
              all(len(q) == 1 and q[0][:2] == (source, j) for j, q in enumerate(clock[u][a:b])), "wrong phase")
        for j in range(a, b):
            v = witness.get((u, j), u)
            check(j < after[v]["end_frame_exclusive"]-after[v]["start_frame"] and
                  seq[u][j] == seq[v][j], "lost source tick")
            spans.append(dict(unit=u, source=source, ordinal=j-a, restart=x["restart"], local=j,
                              witness=v, target=after[v]["start_frame"]+j, direct=v == u,
                              stack=bc.fingerprint(seq[u][j])))
    check(len(segments) == 180 and len({x["unit"] for x in spans}) == 108 and
          len(spans) == len({(x["unit"], x["local"]) for x in spans}) == 4392, "loop coverage")
    return spans


def build(root, render=False):
    prior, pins, baseline, payload = inv.build(root, retain=None if render else ())
    scenes, hosts, parts, clock, recipes, raw, assets, other = payload
    bind = br.speech.previous.policy.outputs(prior, dict(pins), **baseline)
    path = root/inv.OUT
    history.link(pins, path/"SHA256SUMS.txt", shutter.V390)
    check(sha(bind["SHA256SUMS.txt"]) == shutter.V390 and all((path/k).read_bytes() == v for k, v in bind.items()),
          "inventory mismatch")
    units, cues, pages, pcm = shutter.sound(root, pins, parts, other)
    rows = list(units.values())
    br.clock.grid(rows, 35654)
    seq, previous, variants = guards(root, pins, clock, recipes)
    limits, signatures = spans(rows, cues, pages, pcm, seq, scenes)
    keep, aliases, proof = trim(rows, seq, limits, pcm)
    check(len(aliases) == 148 and len(proof) == 15281 and
          {(x["unit"], x["first"], w) for x in aliases if x["end"] == 498 for w in x["witnesses"]} ==
          {(x["unit"], int(x["local_first"]), x["peer"]) for x in previous}, "changed witnesses")
    cuts, clips, text, joined = rebuild(rows, keep, pcm, cues, pages, scenes)
    mapped, buttons = project(cuts, baseline["POSITIONS"], signatures, variants)
    timeline = geo.keyed(cuts, "unit")
    for tick in proof:
        ref = timeline[tick["witness"]]
        tick["target"] = ref["start_frame"]+tick["peer_local"]
        check(tick["target"] < ref["end_frame_exclusive"] and shared.splice.zero_bits(
            joined[tick["target"]*SPF:(tick["target"]+1)*SPF]), "non-silent destination")
    loops = bind_loops(root, pins, rows, cuts, proof, clock, seq)
    full = {p for s in recipes.values() for a in s for p in a}
    retained = {x["unit"]: clock[x["event"]][:keep[x["unit"]]] for x in cuts}
    present = {p for x in cuts for a in recipes[x["event"]][:keep[x["unit"]]] for p in a}
    check(full == present and len({p[0] for p in present}) == 5840 and
          {e: s["runtime_symbolic_node_occurrences"] for e, s in scenes.items() if s["runtime_symbolic_nodes"]}
          == {"ac4901_092": 5}, "layer coverage")
    holds = []
    for q in rows:
        if q["unit"] in signatures:
            e, u = q["event"], q["unit"]
            holds.append(dict(unit=u, active=inv.BUTTONS[e], hold=len(clock[e])-inv.BUTTONS[e],
                              movie_alias=inv.BUTTONS[e]-keep[u], signature=signatures[u], release=False))
    check(sum(x["hold"] for x in holds) == 1148 and sum(x["movie_alias"] for x in holds) == 1428 and
          N+len(proof)+sum(x["hold"]+x["movie_alias"] for x in holds) == 35654, "length accounting")
    summary = dict(group=27, family=F, chapters=len(cuts), old_chapters=len(rows), old_frames=35654,
                   frames=N, seconds=round(N/30, 6), silent_alias_frames=len(proof), suffixes=len(aliases),
                   isolated_button_alias_frames=1428, unresolved_button_frames=1148, positions=len(mapped),
                   routes=162, events=205, pairs=5840, outside=18, unresolved_shutter_edges=len(variants),
                   unresolved_button_edges=len(buttons), symbolic_nodes=5, caption_frames=1236,
                   pages=len(text), cues=len(clips), pcm_sha256=sha(joined), loop_frames=len(loops),
                   loop_frames_direct=sum(1 for x in loops if x["direct"]),
                   loop_frames_mapped=sum(1 for x in loops if not x["direct"]),
                   approved=False, release=False, review_changes=0, media_changes=0)
    tables = dict(CHAPTERS=cuts, CUES=clips, CAPTIONS=text, POSITIONS=mapped, BUTTONS=buttons, SUFFIXES=aliases,
                  WITNESSES=proof, HOLDS=holds, LOOPS=loops)
    return summary, pins, tables, (other[1], retained, assets, joined)


def audit(root):
    summary, pins, tables, _ = build(root)
    return br.speech.previous.policy.outputs(summary, pins, **tables)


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
