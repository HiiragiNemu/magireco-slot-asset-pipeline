"""Audit an existing ranch comparison against both timelines; never create or change media."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re

import numpy as np

from . import audit_native416_ranch_voice_pair as voice
from .audit_final_media_history import check, sha

geo, fam, stages, recut, fifo = voice.geo, voice.fam, voice.stages, voice.recut, voice.fifo
ranch, grid = recut.ranch, voice.grid
OUT = "native416_ranch_conservation_v541_20261216"
V361 = "131BF7DC7846D59D15D248544F894E8C2B975BF355535DD38389EBE62161AD34"
V540 = "47F4D34B1550B4F21112A21CD369C4DCB7CA07889626ADD377D1F37F0431AEAC"


def read_edit(root, pins, *files):
    return geo.readback(root, pins, recut.OUT, V361, files)


def read_old(root, pins, *files):
    return geo.readback(root, pins, ranch.OUT, recut.V360, files)


def typed(rows):
    return [{k: v if k == "event" else int(v) for k, v in z.items()} for z in rows]


def compare_rows(actual, expected):
    check(len(actual) == len(expected) and all(z == {k: str(v) for k, v in w.items()}
          for z, w in zip(actual, expected, strict=True)), "row changed")


def spine(root, pins, spans, routes):
    base, = geo.readback(root, pins, voice.sources.keys.sc.OUT, voice.sources.keys.link.V320, ["EVENTS.csv"])
    tables = defaultdict(dict)
    for z in base:
        if z["family"] != "ac1102":
            continue
        for token in z["routes"].split("|"):
            i, col = map(int, token.split(":"))
            check(z["kind"] == "54" and col not in tables[i], "duplicate row member")
            tables[i][col] = z["event"]
    prior, = read_old(root, pins, "ROUTES.csv")
    compare_rows(routes, recut.forward(prior, spans))
    check(len(tables) == 31 and sum(map(len, tables.values())) == 112 and
          [int(z["row"]) for z in routes if z["v23_forward"] == "False"] == list(range(24, 30)), "row scope")
    for record in routes:
        table = tables[int(record["row"])]
        check([table[j] for j in sorted(table)] == record["events"].split("|"), "route membership changed")


def subtitle(path, length):
    """Frame occupancy including text and line breaks, not merely SRT row count."""
    blocks = path.read_text(encoding="utf-8-sig").strip().split("\n\n")
    clock = voice.sources.keys.review.subtitle_clock(path)
    check(len(blocks) == len(clock), "subtitle parse drift")
    out, pages = [""]*length, []
    for i, (block, times) in enumerate(zip(blocks, clock, strict=True), 1):
        num, timing, *lines = block.splitlines()
        a, b = map(recut.shared.first, times)
        check(num == str(i) and re.fullmatch(r"\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}", timing)
              and 0 <= a < b <= length and lines and all(lines) and not any(out[a:b]), "overlap or broken page")
        value = "\n".join(lines)
        out[a:b] = [value]*(b-a)
        pages.append((a, b, value))
    return out, pages


def subtitles(root, pins, doc, ledger):
    folder = root/recut.OUT
    manifest = {s[66:]: s[:64] for s in (folder/"SHA256SUMS.txt").read_text("utf-8-sig").splitlines()}
    before, after = [], []
    check(len(ledger) == 36 and sum(p["alias"] == "True" for p in ledger) == 2, "wrong ledger")
    for lang in ("ja", "zh"):
        name = f"ac1102__{lang}.srt"
        a, b = root/fifo.V334/"ac1102"/name, folder/name
        geo.history.link(pins, a, doc["captions"]["sidecars"][name])
        geo.history.link(pins, b, manifest[name])
        u, src = subtitle(a, 4091)
        v, dst = subtitle(b, 3527)
        check(len(src) == 36 and len(dst) == 34, "subtitle coverage")
        taken = Counter()
        for row in ledger:
            page = int(row["page"])
            left, right, value = src[page-1]
            check((left, right) == (int(row["start"]), int(row["end"])), "origin moved")
            target = int(row["new_first"]), int(row["new_stop"]), value
            alias = row["event"] != row["target"]
            check(target in dst and str(alias) == row["alias"] and
                  (not alias or row["requests"] == "4024" and recut.TITLES[row["event"]] == row["target"]),
                  "page alias not text-identical")
            taken[dst.index(target)] += 1
        check(Counter(taken.values()) == {1: 32, 2: 2}, "caption count mismatch")
        before.append(u)
        after.append(v)
    return list(zip(*before, strict=True)), list(zip(*after, strict=True))


def audio(root, pins, doc, spans, cues, music):
    d = doc["source_evidence"]
    mix = geo.pinned(pins, Path(d["path"]), d["sha256"])["mix"]
    check(doc["audio_profile"] == "no_bgm" and not doc["human_approved"] and not doc["publishable"] and
          len(cues) == len(mix["cues"]) == 54 and Counter(z["bus"] for z in cues) == {"VOICE": 33, "SE": 21}
          and [(z["event"], z["request"], z["bus"]) for z in music] ==
          [("ac1102_007", "229", "BGM"), ("ac1102_015", "229", "BGM")], "mix inventory")
    by_name = geo.keyed(spans, "event")
    pcm, _, _ = fifo.sound_bank(root, pins)
    old, new = (np.zeros((n*1600, 2), "<f4") for n in (4091, 3527))
    ordered = {(z["unit"], z["request"]): z for z in cues}
    check(len(ordered) == len(cues), "duplicate call")
    for prev, z in zip(mix["cues"], cues, strict=True):
        check(all(z[k] == v for k, v in prev.items()), "voice or SE rebound")
        event, req = z["unit"], z["request"]
        row = by_name[event]
        wave = pcm(z["sha256"])
        n, pos, used = z["samples"], z["start_sample"], z["assigned_samples"]
        first = row["old_first"]*1600+pos
        check(len(wave) == z["granule"] >= n > 0 and not wave[n:].any() and first == z["destination_sample"] and
              0 <= pos and pos+n <= row["old_frames"]*1600 and 0 <= used <= n, "source time shift")
        old[first:first+n] += wave[:n]
        action = z["action"]
        if action in ("whole_line_at_partner", "short_fade_full_at_partner"):
            other = ordered[recut.TITLES[event], req]
            check(other["action"] == "whole" and z["full_source_event"] == other["unit"] and
                  other["assigned_start"] == z["full_source_start"] and
                  all(z[k] == other[k] for k in ("sha256", "sound_id", "samples", "start_sample", "bus")),
                  "not the same sound")
            if action == "whole_line_at_partner":
                check(req == "4024" and used == 0 and z["assigned_start"] is None, "lost speech")
                continue
            check(req == recut.BEDS[event] and used == 128000 and z["fade_samples"] == 480, "wrong fade")
        elif action == "trailing_zeros_only":
            check((event, req, used) == (voice.A, "1062", 281600) and
                  not wave[used:].any() and np.flatnonzero(wave.any(axis=1))[-1] == 280511, "cut audible effect")
        else:
            check(action == "whole" and n == used, "unknown or shortened cue")
        j = z["assigned_start"]
        check(j == row["start_frame"]*1600+pos and pos+used <= row["frames"]*1600, "edit time drift")
        left = wave[:used].copy()
        if z["fade_samples"]:
            recut.fade_effect(left)
        new[j:j+used] += left
    old *= mix["gain"]
    new *= mix["gain"]
    check(sha(old) == mix["pcm_sha256"] == ranch.PCM and sha(new) == recut.PCM, "PCM mismatch")
    return old.reshape(-1, 3200), new.reshape(-1, 3200)


def stacks(spans, schedule, sources):
    """Compare decoded source planes, including transparent samples. Never compare just scene names."""
    old = [[] for _ in range(4091)]
    by_name = geo.keyed(spans, "event")
    planes = ranch.source_keys(sources)
    ranch.compare_loops(planes)
    coverage = recut.underlying(schedule, planes, spans, recut.address_map(spans))
    for z in schedule:
        span = by_name[z["event"]]
        dest, src = recut.dual.indices(z, span["old_frames"])
        layout = tuple(z[k] for k in ("slot", "child_order", "tag", "screen", "renderer_state",
                                      "rectangle", "width", "height", "node_flags"))
        for n, t in zip(dest.tolist(), src.tolist(), strict=True):
            old[span["old_first"]+n].append((layout, planes[z["identity"]][t]))
    before = list(map(tuple, old))
    after = [before[i] for s in spans for i in range(s["old_first"], s["old_first"]+s["frames"])]
    check(all(before) and len(after) == 3527 and set(before) == set(after), "lost layered picture")
    return before, after, coverage


def compare(keys, dest, entry):
    old, donor, new = int(entry["old"]), int(entry["picture_from"]), int(entry["new"])
    check(0 <= old < len(keys) and 0 <= donor < len(keys) and 0 <= new < len(dest), "mapping out of bounds")
    original, edited = keys[old], dest[new]
    check(original == keys[donor] and original[0] == edited[0], "picture or paired donor changed")
    moved = entry["event"] in recut.TITLES and 69 <= int(entry["frame"]) < 80
    check((original[1] != edited[1]) == (original[2] != edited[2]) == moved and
          entry["title_phrase_reassigned"] == str(moved), "unexplained audio or page difference")
    if moved:
        check(entry["target"] == entry["event"] and all(original[2]) and not any(edited[2]),
              "different title exception")
    return moved


def build(root):
    pins = {}
    mapping, route, ledger, edits, raw, cues, music, expected_runs = read_edit(
        root, pins, "FRAME_MAP.csv", "ROUTES.csv", "PAGES.csv", "EDIT.json", "SPANS.csv", "CUES.json",
        "MUSIC_EXCLUDED.json", "RUNS.json")
    chapters, matched, schedule, sources = read_old(root, pins, "CHAPTERS.csv", "SHARED.csv",
                                                    "SCHEDULE.csv", "SOURCES.csv")
    check(edits["status"] == "INTERNAL_COMPARISON_HOLD" and not edits["approved"] and not edits["current_changed"],
          "comparison status")
    spans = typed(raw)
    compare_rows(raw, recut.edits_for(typed([{k: z[k] for k in ("event", "start_frame", "end_frame_exclusive")}
                                              for z in chapters])))
    spine(root, pins, spans, route)
    doc = geo.pinned(pins, root/fifo.V334/"ac1102/PRODUCTION_VERIFICATION.json", voice.V334)
    left_text, right_text = subtitles(root, pins, doc, ledger)
    before, after = audio(root, pins, doc, spans, cues, music)
    pic, other, coverage = stacks(spans, schedule, sources)
    check(coverage == edits["coverage"], "stack coverage changed")
    left = list(zip(pic, map(sha, before), left_text, strict=True))
    right = list(zip(other, map(sha, after), right_text, strict=True))
    exceptions = []
    for z, ref in zip(mapping, recut.address_map(spans), strict=True):
        check(all(z[k] == str(v) for k, v in ref.items()) and int(z["layers"]) == len(pic[ref["old"]]),
              "map drift")
        if compare(left, right, z):
            exceptions.append(dict(event=z["event"], old=z["old"], new=z["new"], local=z["frame"],
                                   request="4024", full_at=recut.TITLES[z["event"]], same_picture=True,
                                   same_sound=False, same_page=False))
    lost, gained = set(left)-set(right), set(right)-set(left)
    check(len(exceptions) == len(lost) == len(gained) == 22 and len(set(left)) == len(set(right)) == 3517,
          "signature change")
    check({left[int(z["old"])] for z in exceptions} == lost and
          {right[int(z["new"])] for z in exceptions} == gained, "unmapped change")
    runs, pairs = recut.shared.all_runs(right), []
    check(runs == expected_runs and max(z["frames"] for z in runs) == 5, "unexpected complete repeats")
    for z in runs:
        k, n = z["left"], z["frames"]
        check(not after[k:k+n].any() and not any(any(t) for t in right_text[k:k+n]), "audible duplicate")
    for z in matched:
        a, b, n = (int(z[k]) for k in ("left_first", "right_first", "frames"))
        check(left[a:a+n] == left[b:b+n] and left[a-1] != left[b-1], "complete overlap")
        lead = 0
        while a > lead and pic[a-lead-1] == pic[b-lead-1]:
            lead += 1
        check(all(left[j] != left[b+j-a] for j in range(a-lead, a)) and
              all(int(t["picture_from"]) == b+k and t["target"] == z["other"]
                  for k, t in enumerate(mapping[a:a+n])), "overtrim or rebind")
        pairs.append(dict(**z, picture_only_lead=lead, shared_picture_frames=n+lead,
                          reassigned_from=int(mapping[a]["new"]), reassigned_until=int(mapping[a+n-1]["new"])+1,
                          pcm_equal=True, captions_equal=True, layers_equal=True))
    check([(z["picture_only_lead"], int(z["frames"])) for z in pairs] == [(30, 130), (30, 121), (72, 313)],
          "overlap scope")
    summary = dict(events=len(spans), route_rows=len(route), old_frames=len(left), new_frames=len(right),
                   merged=sum(int(z["frames"]) for z in pairs), preserve_distinct_leads=sum(
                       z["picture_only_lead"] for z in pairs), distinct_stacks=len(set(pic)),
                   distinct_signatures_each=len(set(left)), common_signatures=len(set(left)&set(right)),
                   changed_contexts=len(exceptions), repeated_frames=len(right)-len(set(right)),
                   longest_repeat=runs[0]["frames"], voiced_repeats=0,
                   scope="Primary composition, original mixed PCM and both SRT tracks. Reassigned title speech "
                         "changes 22 frames even though the number of unique signatures is unchanged. "
                         "No claim of equivalent triggering or rendered AAC identity.",
                   approved=False, render_allowed=False, upload=False)
    return stages.policy.outputs(summary, pins, PAIRS=pairs, CHANGES=exceptions, REMAINING_RUNS=runs)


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
