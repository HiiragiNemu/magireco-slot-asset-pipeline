"""Audit 07 and 08 at frame level without treating equal pictures as equal branches."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np

from . import audit_ac1101_compact_edit as draft
from . import audit_native416_branch_media_units as units
from .audit_final_media_history import check, sha

fam, geo, prev = draft.fam, draft.geo, draft.audit
audio, src, SPF = units.audio, units.audit, draft.SPF
OUT = "native416_paint_rocket_repeats_v488_20261216"
V411 = "42034A182CA83CD6232F5A99AA78CA049ED19987EFFB75743D4A45125C75EDE0"


def ranges(keys, scenes):
    """Report maximal equal diagonals, split at boundaries on *either* side. Never sum their lengths."""
    check(len(keys) == len(scenes) > 0, "unequal edit tracks")
    pieces = []
    for z in prev.pairs.all_runs(keys):
        left, right, n = z["left"], z["right"], z["frames"]
        pos = 0
        while pos < n:
            i, j = left+pos, right+pos
            l, r = scenes[i], scenes[j]
            stop = pos+1
            while stop < n and scenes[left+stop] == l and scenes[right+stop] == r:
                stop += 1
            pieces.append(dict(left=i, right=j, length=stop-pos, left_event=l, right_event=r, across=l != r,
                               overlaps=i+stop-pos > j, uninterrupted=n))
            pos = stop
    return sorted(pieces, key=lambda x: (-x["length"], x["left"], x["right"]))


def unique_map(keys):
    """Map all repeats to a first representative, including one-frame matches and self-overlap."""
    first = {}
    return [first.setdefault(key, i) for i, key in enumerate(keys)]


def routes(events, rows, selected):
    visits = defaultdict(dict)
    for z in events:
        if z["family"] not in units.FAMILIES.values():
            continue
        for token in z["selector_visits"].split("|"):
            kind, row, slot = map(int, token.split(":"))
            check(kind == (200 if z["family"] == "ac7206" else 201) and slot not in visits[kind, row],
                  "selector collision")
            visits[kind, row][slot] = z["event"]
    result = []
    for x in rows:
        k, i = int(x["group"]), int(x["row"])
        v = visits.pop((k+193, i))
        path = [v[p] for p in sorted(v)]
        kept = [e for e in path if e in selected]
        deferred = [e for e in path if e not in selected]
        check(sorted(v) == json.loads(x["selectors"]) and ">".join(path) == x["path"] and
              ">".join(kept) == x["covered"] and kept == [e for e in selected if e in path] and
              deferred == [item.split(":")[0] for item in x["deferred"].split("|") if item], "different route")
        result.append(dict(group=k, row=i, path=x["path"], first="|".join(str(selected[z]) for z in kept),
                           deferred=x["deferred"], complete_event_list=not deferred, complete_game=False))
    check(not visits and len(result) == 45 and sum(not z["complete_event_list"] for z in result) == 19,
          "lost paths")
    return result


def page_keys(group, report, pages, tracks, n):
    keys = [[] for _ in range(n)]
    check(len(tracks) == 2 and {z["edition"] for z in tracks} == set(prev.pg.LANG), "language scope")
    for x in tracks:
        l = x["edition"]
        chosen = [p for p in pages if p["group"] == str(group) and p["edition"] == l]
        check(int(x["pages"]) == report["captions"]["pages"] == len(chosen)
              and int(x["frames"]) == n and x["max_residual"] == "0", "caption burn drift")
        for p, page in zip(chosen, report["captions"]["page_windows"], strict=True):
            a, b = int(p["first"]), int(p["end"])
            check((a, b, int(p["page"])) == (page["start"], page["end"], page["page"])
                  and 0 <= a < b <= n and p["lost"] == "0", "page interval mismatch")
            for t in range(a, b):
                keys[t].append((l, p["text"]))
    return [sha(repr(tuple(sorted(t))).encode()) for t in keys]


def visual(n, selected, db, packs, chapters, clocks):
    frame_ids, owners, sections, frames = [], [], [], {}
    for scene, ch in chapters.items():
        choices = [z for z in selected if z["event"] == scene]
        start = ch["start_frame"]
        check(start == len(frame_ids) and choices, "gap or no picture section")
        for z in choices:
            key = z["identity"]
            if key not in frames:
                raw, ids, opaque, packets = src.original(db[key], packs)
                check(sha(raw) == z["decoded_sha256"] and opaque == len(ids) == len(raw) and not packets,
                      "unexpected embedded audio or alpha")
                frames[key] = ids
            ids = frames[key]
            a, b, hold = (int(z[k]) for k in ("start", "end", "hold"))
            check(a == len(frame_ids) and b-a == len(ids) and hold >= 0 and
                  sha("".join(ids).encode()) == z["pairs_sha256"] and db[key]["raw_sha256"] == z["raw_sha256"],
                  "source interval drift")
            frame_ids.extend(ids+[ids[-1]]*hold)
            owners.extend([scene]*(b-a+hold))
            sections.extend([(key, min(i, b-a-1), i >= b-a) for i in range(b-a+hold)])
        end = ch["end_frame_exclusive"]
        check(end == len(frame_ids) and clocks[scene]["group"] == str(n) and
              sha("".join(frame_ids[start:end]).encode()) == clocks[scene]["edited_sha256"], "edited clock drift")
    return frame_ids, owners, sections


def cuts(group, mix, cues):
    cache, result = {}, []
    for z, row in zip(mix["cues"], cues, strict=True):
        digest, n = z["sha256"], z["granule"]
        if digest not in cache:
            cache[digest] = prev.ogg.exact(Path(z["source"]), digest, n)
        wave = cache[digest]
        count = row["samples"]
        check(row["pcm_sha256"] == sha(wave[:count]) and count <= len(wave) == n, "granule mismatch")
        if count < n:
            result.append(dict(group=group, event=row["event"], request=row["request"], bus=row["bus"],
                               omitted=n-count, peak=float(np.abs(wave[count:]).max()), prior_rule=row["rule"]))
    return result


def classify(k, keys, owners, sections, silent):
    indices = unique_map(keys)
    check(len(indices) == len(owners) == len(sections) == len(silent), "clock difference")
    frames, repeats = [], []
    for i, ((picture, pcm, text), j) in enumerate(zip(keys, indices, strict=True)):
        source, ix, hold = sections[i]
        frames.append(dict(group=k, event=owners[i], frame=i, identity=source, source_index=ix, held=hold,
                           picture_pair=picture, stereo=pcm, text=text, silent=bool(silent[i]), first=j))
        if i != j:
            check(j < i and indices[j] == j and keys[i] == keys[j], "noncanonical alias")
            repeats.append(dict(group=k, frame=i, event=owners[i], first=j, target_event=owners[j],
                                silent=bool(silent[i]), hold=hold, across=owners[i] != owners[j], auto_cut=False))
    return frames, repeats


def build(root):
    pins = {}
    queue, versions = geo.readback(root, pins, draft.hub.OUT, draft.V483,
                                     ["FIRST_WATCH.csv", "GROUPS_BY_EDITION.csv"])
    shots, = src.signed(root, pins, src.OUT, units.rocket.V408, "SECTIONS.csv")
    ledger, = geo.readback(root, pins, audio.OUT, units.V410, ["CUES.csv"])
    events, = geo.readback(root, pins, prev.commands.OUT, prev.V454, ["EVENTS.csv"])
    pages, = geo.readback(root, pins, prev.pg.OUT, prev.burns.V480, ["PAGES.csv"])
    tracks, = geo.readback(root, pins, prev.burns.OUT, prev.V481, ["TRACKS.csv"])
    blocks, choices = geo.readback(root, pins, units.OUT, V411, ["BASE_CLOCKS.csv", "ROUTES.csv"])
    clocks = geo.keyed(blocks, "event")
    _, db, packs = src.sources(root, pins)
    totals, all_ticks, aliases, windows, tails, selected = [], [], [], [], [], {}
    for k, family in units.FAMILIES.items():
        def pick(data):
            return [z for z in data if z["group"] == str(k)]
        item, = pick(queue)
        report, doc = audio.prior_mix(item, pins)
        mix = doc["mix"]
        pcm, chapters, cues, _ = audio.reconstruct(k, mix, pins)
        versions_now, _, score = audio.verify_tracks(k, report, doc, item, pins, pcm)
        check({(x["edition"], x["path"], x["sha256"]) for x in versions_now} ==
              {(z["edition"], z["path"], z["sha256"]) for z in pick(versions)
               if z["status"] == "FIRST_WATCH" and z["approved"] == z["upload"] == "False"} and
              family == item["family"] and geo.history.csv_bytes(cues) == geo.history.csv_bytes(pick(ledger)),
              "different review group")
        tails.extend(cuts(k, mix, cues))
        ids, owners, placed = visual(k, pick(shots), db, packs, chapters, clocks)
        n = len(ids)
        check(n == int(item["frame_count"]) and len(pcm) == n*SPF, "mux clock")
        text = page_keys(k, report, pages, pick(tracks), n)
        selected.update({e: z["start_frame"] for e, z in chapters.items()})
        samples = pcm.reshape(n, SPF, 2)
        keys = [(p, sha(block), txt) for p, block, txt in zip(ids, samples, text, strict=True)]
        check(unique_map(keys) == unique_map([key[:2] for key in keys]), "subtitles distinguish equal AV")
        frames, repeats = classify(k, keys, owners, placed, ~samples.any(axis=(1, 2)))
        all_ticks.extend(frames)
        aliases.extend(repeats)
        split = ranges(keys, owners)
        windows.extend(dict(group=k, **z) for z in split)
        longest = next(z for z in split if z["across"])
        counts = Counter(("cross" if z["across"] else "self", z["silent"]) for z in repeats)
        totals.append(dict(group=k, family=family, frames=n, chapters=len(chapters), distinct=len(set(keys)),
            repeated_positions=len(repeats), cross_signal=counts["cross", False], cross_silent=counts["cross", True],
            self_silent=counts["self", True], self_signal=counts["self", False],
            raw_max=max(z["uninterrupted"] for z in split), cross_max=longest["length"],
            first=longest["left"], second=longest["right"], longest_self=max(z["length"] for z in split
            if not z["across"]), min_chapter_cosine=round(score, 9), auto_withdraw=False))
    trace = routes(events, choices, selected)
    check(len(selected) == 19 and selected.keys() == clocks.keys() and
          [(z["frames"], z["distinct"], z["cross_max"], z["first"], z["second"]) for z in totals] ==
          [(1620, 1522, 24, 544, 1399), (1354, 1327, 10, 255, 488)] and
          len(tails) == 4 and [z["request"] for z in tails if z["peak"]] == ["10404"] and
          all(z["omitted"] == 1 and z["bus"] == "SE" for z in tails), "new time or sample issue")
    summary = dict(groups=totals, routes=len(trace), presented_events=len(selected), deferred_events=4,
                   repeated_positions=len(aliases), render_allowed=False, human_approved=False, upload=False,
                   scope="Uncompressed source planes with editorial PCM and both caption texts. Not MP4 byte repeats. "
                         "Split by chapter. Silent holds, active effects and repeated starts must be handled separately.")
    return fam.stages.policy.outputs(summary, pins, FRAMES=all_ticks, ALIASES=aliases, RUNS=windows,
                                     ROUTES=trace, GROUPS=totals, TAILS=tails)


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
