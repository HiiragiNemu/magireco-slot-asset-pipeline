"""Measure distinct decoded card inputs. Not shader, runtime, release or acceptance evidence."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from . import audit_ac5101_card_dispatch as card
from . import audit_native416_entry_effects as effects
from .audit_ac0915_layer_coverage import partial_runs
from .audit_final_media_history import check, sha

geo, history = card.geo, card.history
OUT = "ac5101_card_coverage_v424_20261213"
V423 = "353FCB37C8CE7111BBC1EC65C53E042E2740B7324EB1D92943D060B8F860D6F8"
SHAPE = {"base": (120, 0, 1), "line": (360, 240, 7), "entry": (289, 109, 1),
         "result": (175, 85, 1), "effect": (142, 82, 3), "flash": (30, 0, 1)}
N = card.CUT


def rebuild(host, layers, result):
    """Replay the signed run table, independently check the source coordinate at each parent tick."""
    role = host["role"]
    length, loop, renderer = SHAPE[role]
    once = role == "flash"
    stop = 13 if role == "line" and result else N
    clock = [t if t < length else None if once else loop+(t-length) % (length-loop) for t in range(N)]
    check((int(host["frames"]), int(host["loop"]), int(host["opacity_end"])) == (length, loop, stop)
          and json.loads(host["flags"]) == [0, 3 if loop else 2, int(not once)]
          and sha(history.json_bytes(clock)) == host["clock_sha256"], "changed host clock")
    plan = [None]*N
    expected = [None]*length
    for x in layers:
        check((x["host"], x["event"], x["role"], int(x["nonzero_stop"])) ==
              (host["name"], host["event"], role, stop), "host mismatch")
        key, runs = x["identity"], json.loads(x["default_runs"])
        if not key:
            check(x["default_skip"] == "True" and not runs and x["peer_not_substitute"], "unbound layer")
            continue
        a, b = int(x["first"]), int(x["end"])
        check(0 <= a < b <= length and x["default_skip"] == "False" and int(x["renderer"]) == renderer
              and float(x["opacity"]) == 1 and not any(expected[a:b]), "invalid role partition")
        expected[a:b] = [(key, j) for j in range(b-a)]
        for i, end, j in runs:
            check(0 <= i < end <= stop and 0 <= j <= b-a-(end-i) and not any(plan[i:end]), "invalid run")
            plan[i:end] = [(key, u) for u in range(j, j+end-i)]
    check(all(expected) and plan == [expected[t] if t is not None and i < stop else None
                                    for i, t in enumerate(clock)], "incomplete run replay")
    return plan


def plans_for(cards, hosts, layers):
    by_site = defaultdict(list)
    by_event = defaultdict(list)
    for x in layers:
        by_site[x["event"], x["role"]].append(x)
    for h in hosts:
        by_event[h["event"]].append(h)
    plans = {}
    for x in cards:
        e = x["event"]
        result = x["selector"] == "5"
        check(x["selector"] in ("0", "5") and int(x["cut_frames"]) == N and e not in plans,
              "unexpected card")
        hh = by_event.pop(e)
        expected = ["base", "line"]+(["result", "effect", "flash"] if result else ["entry"])
        check([h["role"] for h in hh] == expected, "unexpected stack")
        plans[e] = {h["role"]: rebuild(h, by_site.pop((e, h["role"])), result) for h in hh}
    check(not by_site and not by_event, "unclaimed layer or host")
    return plans


def decode(assets, packs, plans):
    used, roles, counts = defaultdict(set), defaultdict(set), Counter()
    for tracks in plans.values():
        for role, plan in tracks.items():
            for p in plan:
                if p:
                    key, j = p
                    used[key].add(j)
                    roles[key].add(role)
                    counts[role] += 1
    bank, mattes, lines, sources = {}, {}, {}, []
    for key, selected in sorted(used.items()):
        role, = roles[key]
        x = assets[key]
        c, alpha, ids, meta = effects.planes(packs, dict(x, width=416, height=232), x["raw_sha256"])
        check(selected == set(range(len(ids))) and not meta["ignored_sfa_packets"], "source coverage or audio")
        hi, lo = alpha.max(axis=1), alpha.min(axis=1)
        bank[key] = [d if m else None for d, m in zip(ids, hi, strict=True)]
        # Retain only the two planes used by the five entry comparisons.
        if role == "entry":
            mattes[key] = alpha.copy()
        if role == "line":
            check(meta["alpha_min"] == 255, "nonopaque line input")
            lines[key] = c
        sources.append(dict(**meta, role=role, source=x["name"], addressed=len(selected),
                            fully_clear=int(sum(hi == 0)), fully_opaque=int(sum(lo == 255)),
                            active_pairs=len(set(bank[key])-{None})))
    return bank, mattes, lines, sources, counts


def witnesses(left, right, matte, width=416, height=232):
    """Compare Y where foreground alpha is exactly zero, UV only in fully open 2x2 cells."""
    area = width*height
    check(width % 2 == height % 2 == 0 and left.shape == right.shape == (area*3//2,)
          and matte.shape == (area,), "different grids")
    mask = matte.reshape(height, width) == 0
    cells = mask[::2, ::2] & mask[::2, 1::2] & mask[1::2, ::2] & mask[1::2, 1::2]
    delta = np.abs(np.subtract(left, right, dtype=np.int16))
    dy = delta[:area].reshape(height, width)
    uv = delta[area:].reshape(2, height//2, width//2)
    return (int(np.count_nonzero(mask & (dy != 0))), int(np.count_nonzero(mask & (dy >= 8))),
            int(np.count_nonzero(cells & ((uv[0] != 0) | (uv[1] != 0)))),
            int(np.count_nonzero(cells & ((uv[0] >= 8) | (uv[1] >= 8)))))


def compare_entries(plans, mattes, lines):
    groups = defaultdict(list)
    for e, p in plans.items():
        if "entry" in p:
            groups[tuple(p["entry"])].append(e)
    rows, trace = [], []
    for fg, events in groups.items():
        left, right = sorted(events, key=lambda e: plans[e]["line"][0][0])
        a, b = plans[left], plans[right]
        check(a["base"] == b["base"] and {k for k, _ in a["line"]} == {"patch:139", "patch:140"}
              and {k for k, _ in b["line"]} == {"patch:141", "patch:142"}, "unexpected variant")
        raw, exposed, strong = [], [], []
        for t, ((f, j), (l, li), (r, ri)) in enumerate(zip(fg, a["line"], b["line"], strict=True)):
            x, y = lines[l][li], lines[r][ri]
            dy, sy, duv, suv = witnesses(x, y, mattes[f][j])
            if not np.array_equal(x, y):
                raw.append(t)
            if dy or duv:
                exposed.append(t)
            if sy or suv:
                strong.append(t)
            trace.append(dict(ordinary=left, rainbow=right, frame=t, fg=f, fg_frame=j, line=l, line_frame=li,
                              alt=r, alt_frame=ri, open_different_y=dy, open_y_delta_ge8=sy,
                              open_different_uv_cells=duv, open_uv_delta_ge8=suv))
        rows.append(dict(ordinary=left, rainbow=right, matched_foreground_frames=len(fg),
                         different_line_frames=len(raw), open_difference_frames=len(exposed),
                         first_open=exposed[0] if exposed else None, last_open=exposed[-1] if exposed else None,
                         open_delta_ge8_frames=len(strong), shader_proven=False, safe_to_merge=False))
    return rows, trace

def stack_keys(tracks, bank):
    """Content-based input identity: keep lower layers; do not predict a shader or occlusion."""
    frames = []
    for stack in zip(*tracks.values(), strict=True):
        keys = []
        for role, p in zip(tracks, stack, strict=True):
            if p is not None:
                digest = bank[p[0]][p[1]]
                if digest:
                    keys.append((SHAPE[role][2], digest))
        check(keys, "empty card stack")
        frames.append(tuple(keys))
    return frames


def compare(left, right, same=False):
    hits = [(n, i, j) for i, j, n in partial_runs(left, right) if not same or i < j]
    n, i, j = min(hits, key=lambda x: (-x[0], x[1], x[2]), default=(0, None, None))
    return dict(longest=n, left_start=i, right_start=j, spans=len(hits), identical=left == right and not same)


def shared_prefixes(rows, models):
    """Group nested prefixes once by content; preserve all distinct SEs and following frames."""
    families = defaultdict(list)
    for x in rows:
        families[models[x["event"]][0]].append(x)
    report = []

    def visit(group, start):
        if len(group) < 2:
            return
        i = start
        while i < len(models[group[0]["event"]]):
            children = defaultdict(list)
            for x in group:
                children[models[x["event"]][i]].append(x)
            if len(children) > 1:
                break
            i += 1
        reqs = sorted({x["request"] for x in group})
        report.append(dict(events="|".join(sorted(x["event"] for x in group)),
                           first=start, end=i, members=len(group), requests="|".join(reqs),
                           same_se=len(reqs) == 1, candidate_repeated_input_ticks=(i-start)*(len(group)-1),
                           automatic_trim=False))
        if i < len(models[group[0]["event"]]):
            for subset in children.values():
                visit(subset, i)
    for family in families.values():
        visit(family, 0)
    return report


def coverage_end(tracks):
    """First prefix covering all scheduled source addresses, NOT a sufficient narrative cut."""
    seen = set()
    end = 0
    for i, frame in enumerate(zip(*tracks.values(), strict=True)):
        for p in frame:
            if p is not None and p not in seen:
                end = i+1
                seen.add(p)
    return end


def content(cards, plans, bank, sound):
    rows, models, pairs = [], {}, []
    audio = geo.keyed(sound, "request")
    for x in cards:
        e, req = x["event"], x["request"]
        tracks = plans[e]
        frames = stack_keys(tracks, bank)
        fg = "entry" if "entry" in tracks else "result"
        s = audio[req]
        check(s["bus"] == "SE" and int(x["se_start_sample"]) == 0 and
              (int(s["decoded_samples"]), int(s["signal_end"])) == card.SOUND[req][1:], "wrong audio")
        end = coverage_end(tracks)
        full, nonzero = [(int(s[k])+1599)//1600 for k in ("decoded_samples", "signal_end")]
        check(end == (360 if fg == "entry" else 175) and 0 < nonzero <= full <= N, "coverage changed")
        repeat = compare(frames, frames, True)
        foreground = [bank[k][j] for k, j in tracks[fg]]
        rows.append(dict(event=e, role=fg, cells=x["cells"], uses=x["uses"], request=req, signal=x["callSign"],
                         trigger=x["signal_frame"], distinct_stack_inputs=len(set(frames)),
                         source_prefix=end, se_signal_frames=nonzero, se_full_frames=full,
                         full_se_after_source_prefix=max(0, full-end), input_sha256=sha(history.json_bytes(frames)),
                         foreground_sha256=sha(history.json_bytes(foreground)), internal_max=repeat["longest"],
                         repeat_i=repeat["left_start"], repeat_j=repeat["right_start"], live_proven=False))
        models[e] = frames
    for x, y in combinations(rows, 2):
        a, b = x["event"], y["event"]
        pairs.append(dict(left=a, right=b, same_request=x["request"] == y["request"],
                          same_foreground=x["foreground_sha256"] == y["foreground_sha256"],
                          **compare(models[a], models[b])))
    return rows, pairs, shared_prefixes(rows, models)


def examine(root):
    pins = {}
    cards, hosts, layers, sound, routes, previous = geo.readback(
        root, pins, card.OUT, V423, ["CARDS.csv", "HOSTS.csv", "LAYERS.csv", "SOUND.csv", "DIRINFO.csv", "SUMMARY.json"])
    check(previous["family"] == "ac5101" and previous["default_schedule_only"] and not previous["runtime_observed"]
          and len(routes) == 45 and len(cards) == 35 and len(layers) == 310 and len(hosts) == 155, "scope drift")
    plans = plans_for(cards, hosts, layers)
    _, db, packs = card.audit.sources(root, pins)
    bank, mattes, lines, sources, counts = decode(db, packs, plans)
    entrances, trace = compare_entries(plans, mattes, lines)
    rows, pairs, groups = content(cards, plans, bank, sound)
    first_frames = sum(x["frames"] for x in sources)
    check(counts == {"base": 12600, "line": 3925, "entry": 3600, "result": 9000, "effect": 9000, "flash": 750}
          and len(bank) == 68 and first_frames == 6832 and len(pairs) == 595 and len(trace) == 1800,
          "unexpected frame population")
    check(Counter((p["longest"], p["same_request"]) for p in pairs if p["spans"]) ==
          {(52, True): 8, (53, True): 12, (13, False): 8} and all(
              p["spans"] == 1 and p["left_start"] == p["right_start"] == 0
              for p in pairs if p["longest"]), "unreviewed input overlap")
    check(all(x["open_difference_frames"] == N and x["open_delta_ge8_frames"] == 355 for x in entrances)
          and sum(p["same_foreground"] for p in pairs) == 5
          and all(not p["longest"] for p in pairs if p["same_foreground"])
          and all(x["distinct_stack_inputs"] == N for x in rows), "different card evidence")
    summary = dict(family="ac5101", raw_sources=len(sources), raw_frames=first_frames,
                   raw_bytes=sum(x["size"] for x in sources), scheduled_by_role=counts,
                   addressed_ticks=sum(counts.values()), distinct_input_sequences=len({x["input_sha256"] for x in rows}),
                   different_foregrounds=len({x["foreground_sha256"] for x in rows}),
                   cards=len(rows), pairs=len(pairs), identical_pairs=sum(p["identical"] for p in pairs),
                   shared_foreground_pairs=sum(p["same_foreground"] for p in pairs),
                   longest_shared_span=max(x["longest"] for x in pairs), longest_internal=max(x["internal_max"] for x in rows),
                   shared_prefix_segments=len(groups),
                   same_se_repeat_ticks=sum(x["candidate_repeated_input_ticks"] for x in groups if x["same_se"]),
                   different_se_repeat_ticks=sum(x["candidate_repeated_input_ticks"] for x in groups if not x["same_se"]),
                   entrance_variant_pairs=len(entrances), open_frames=[x["open_difference_frames"] for x in entrances],
                   open_frames_ge8=[x["open_delta_ge8_frames"] for x in entrances],
                   signal_frames=Counter(x["se_signal_frames"] for x in rows),
                   se_past_source_prefix=Counter(x["full_se_after_source_prefix"] for x in rows),
                   default_inputs_only=True, release_changes=0, safe_merges=0, approved=False,
                   blockers="callSign recipient, optional remap, state 7 shader and final screen unobserved")
    return card.cz.br.speech.previous.policy.outputs(summary, pins, SOURCES=sources, CARDS=rows, PAIRS=pairs,
                                                     ENTRY_PAIRS=entrances, OPEN_SAMPLES=trace, PREFIXES=groups)


def run(root, mode):
    folder, out = root/OUT, examine(root)
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "different results")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
