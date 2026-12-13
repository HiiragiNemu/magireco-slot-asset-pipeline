"""Compare scheduled ac5101 card composites and SE prefixes, not a capture or a public release."""
import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac5004_chance_layers as layered
from . import audit_ac5101_screen_blend as gl
from . import build_ac5101_transformation_collection as transformations
from .audit_final_media_history import check, sha

cv, card, geo, history = gl.coverage, gl.card, gl.geo, gl.history
OUT = "ac5101_card_composition_v430_20261214"
V429 = "C7D10F9BA6638A978233DD001282FC023B7BA866E120AE83A0928A378EB4075E"
V422 = "C00F81CCC96D4AFA6FC8334E5AC42ACDFF7DEDD1E04381E4D2584B38C0EA8E4F"
SPF = card.base.SPF
RGB, PIXELS = (232, 416, 3), (416*232*3//2,)


def read_sources(root, pins):
    evidence = gl.examine(root)
    check(sha(evidence["SHA256SUMS.txt"]) == V429, "blend path changed")
    for k, v in evidence.items():
        history.link(pins, root/gl.OUT/k, sha(v))
    cards, hosts, layers, effects, routes = geo.readback(root, pins, card.OUT, cv.V423,
        ["CARDS.csv", "HOSTS.csv", "LAYERS.csv", "SOUND.csv", "DIRINFO.csv"])
    prior, files, prefixes = geo.readback(root, pins, cv.OUT, gl.V424, ["CARDS.csv", "SOURCES.csv", "PREFIXES.csv"])
    chapters, = geo.readback(root, pins, transformations.OUT, V422, ["CHAPTERS.csv"])
    plans = cv.plans_for(cards, hosts, layers)
    check(len(routes) == 45 and len(plans) == len(cards) == len(prior) == 35, "wrong scope")
    _, db, packs = card.audit.sources(root, pins)
    bank, frames = {}, {}
    for ref in files:
        key = ref["identity"]
        check(key not in bank and db[key]["raw_sha256"] == ref["sha256"] and
              db[key]["name"] == ref["source"], "source lookup")
        video, alpha, ids, stats = cv.effects.planes(packs, dict(db[key], width=416, height=232), ref["sha256"])
        check(all(str(v) == ref[k] for k, v in stats.items()) and not stats["ignored_sfa_packets"], "decode drift")
        rgb = layered.entry.rev.convert(video, "yuv420p", "rgb24", RGB)
        matte = alpha.reshape(len(alpha), *RGB[:2])
        if ref["role"] in ("base", "line", "effect"):
            check(np.all(matte == 255), "non-opaque layer")
        bank[key] = (rgb, matte)
        frames[key] = [v if a.any() else None for a, v in zip(matte, ids, strict=True)]
    rows, _, groups = cv.content(cards, plans, frames, effects)
    check(history.csv_bytes(rows) == (root/cv.OUT/"CARDS.csv").read_bytes()
          and history.csv_bytes(groups) == (root/cv.OUT/"PREFIXES.csv").read_bytes() and
          sum(len(x) for x in frames.values()) == 6832, "source coverage changed")
    wave = {}
    for q in effects:
        path = Path(q["file"])
        history.link(pins, path, q["sha256"])
        k = q["request"]
        x = card.six.limit.audio(path)
        check(k not in wave and q["bus"] == "SE" and sha(x) == q["pcm_sha256"] and
              card.SOUND[k][1] == len(x) and np.isfinite(x).all(), "unverified effect")
        wave[k] = x
    return plans, bank, frames, rows, wave, routes, chapters, prefixes


def take(plan, bank, start, end, channel=0):
    check(0 <= start < end <= len(plan) and all(plan[start:end]), "empty or incomplete placement")
    return np.stack([bank[key][channel][t] for key, t in plan[start:end]])


def render(stack, bank, n):
    """Use successful destination copy. Compute also the zero-program alternative only where line is active."""
    entry = "entry" in stack
    window = n if entry else 13
    check(n == cv.coverage_end(stack) == (360 if entry else 175), "lost scheduled frames")
    order = ["base", "line", "entry"] if entry else ["base", "line", "result", "effect", "flash"]
    check(list(stack) == order and all(stack["line"][:window]) and not any(stack["line"][window:]),
          "wrong opacity or layer order")
    dst = np.empty((n, *RGB), np.uint8)
    fallback = np.empty((window, *RGB), np.uint8)
    for i in range(0, n, 30):
        j = min(i+30, n)
        base = take(stack["base"], bank, i, j)
        end = min(j, window)
        if i < end:
            line = take(stack["line"], bank, i, end)
            base[:end-i] = gl.screen(base[:end-i], line)
            fallback[i:end] = line
        top = stack[order[2]]
        rgb = take(top, bank, i, j)
        alpha = take(top, bank, i, j, 1)
        effect = take(stack["effect"], bank, i, j) if not entry else None
        flash = (take(stack["flash"], bank, i, j), take(stack["flash"], bank, i, j, 1)) if not entry and not i else None

        def upper(buffer):
            stop = len(buffer)
            result = geo.duo.source_over(buffer, rgb[:stop], alpha[:stop])
            if effect is not None:
                result = gl.glow(result, effect[:stop])
            if flash is not None:
                result = geo.duo.source_over(result, flash[0][:stop], flash[1][:stop])
            return result

        dst[i:j] = upper(base)
        if i < end:
            fallback[i:end] = upper(fallback[i:end])
    return dst, fallback


def sensitivity(dst, alt):
    check(len(dst) >= len(alt) > 0 and dst.shape[1:] == alt.shape[1:], "invalid comparison window")
    different, strong, pixels, peak, total = [], [], 0, 0, 0
    for i in range(0, len(alt), 30):
        delta = np.abs(dst[i:min(len(alt), i+30)].astype(np.int16)-alt[i:i+30])
        per_frame = delta.max(axis=(1, 2, 3))
        different.extend((i+np.flatnonzero(per_frame)).tolist())
        strong.extend((i+np.flatnonzero(per_frame >= 8)).tolist())
        pixels += int(np.count_nonzero(delta.max(axis=-1)))
        peak = max(peak, int(delta.max()))
        total += int(delta.sum())
    return dict(line_frames=len(alt), changed=len(different), ge8=len(strong), peak=peak,
                pixels=pixels, mae=round(total/alt.size, 6), first=different[:1], last=different[-1:],
                fallback_sha256=sha(alt), screen_sha256=sha(dst[:len(alt)]))


def sound_prefix(x, n):
    size = n*SPF
    check(n > 0 and x.ndim == 2 and x.shape[1] == 2 and len(x) > 0 and
          np.isfinite(x).all() and not np.any(x[size:]), "invalid audio or nonzero sound tail")
    result = np.zeros((size, 2), "<f4")
    used = min(size, len(x))
    result[:used] = x[:used]
    return result, len(x)-used


def longest(a, b):
    return max((z for z in cv.partial_runs(a, b)), key=lambda z: z[2], default=(None, None, 0))


def prefix_map(order, visuals, audio, inputs):
    """Only skip a common initial A/V interval already present at the start of a kept segment."""
    kept = []
    skips = {}
    for e in order:
        check(e not in skips and len(visuals[e]) == len(audio[e]) == len(inputs[e]) > 0, "clock mismatch")
        best, donor = 0, ""
        for d in kept:
            span = 0
            for left, right in zip(zip(visuals[d], audio[d], inputs[d], strict=True),
                                   zip(visuals[e], audio[e], inputs[e], strict=True)):
                if left != right:
                    break
                span += 1
            if span > best:
                best, donor = span, d
        check(best < len(visuals[e]), "whole duplicate or nested event needs review")
        skips[e] = (best, donor)
        if not best:
            kept.append(e)
    return skips


def group_map(routes, titles, cards):
    check([int(x["row"]) for x in routes] == list(range(45)) and
          len({x["event"] for x in titles}) == len(titles) == 10, "wrong direction grid")
    people = geo.keyed(titles, "event")
    card_map = geo.keyed(cards, "event")
    seen, groups = [], []
    for entry in dict.fromkeys(x["entry"] for x in routes):
        rows = [x for x in routes if x["entry"] == entry]
        transformations_here = [x["transformation"] for x in rows if x["transformation"]]
        check(len(transformations_here) == 2 and len(set(transformations_here)) == 1, "identity mismatch")
        name = transformations_here[0]
        check(name in people, "unknown or reused transformation")
        title = people.pop(name)
        results = list(dict.fromkeys(x["result"] for x in rows))
        requests = [card_map[q]["request"] for q in results]
        check(requests in (["1527", "1528", "1529"], ["1528", "1529"]) and
              card_map[entry]["request"] == "1513" and card_map[entry]["role"] == "entry" and
              all(card_map[e]["role"] == "result" and
                  [x["transformation"] for x in rows if x["result"] == e] ==
                  ([""] if card_map[e]["request"] == "1527" else ["", name]) for e in results),
              "unbound strength or transformation")
        seen.extend([entry, *results])
        groups.append(dict(entry=entry, transformation=name, results=results, title=title["title"],
                           rows=[int(x["row"]) for x in rows]))
    check(not people and seen == [x["event"] for x in cards] and len(set(seen)) == 35, "lost card")
    return groups


def build(root):
    pins = {}
    plans, bank, lookup, cards, waves, routes, bookmarks, prior = read_sources(root, pins)
    groups = group_map(routes, bookmarks, cards)
    visuals, audio, inputs, pixels, mix, impacts = {}, {}, {}, {}, {}, []
    for x in cards:
        e, n = x["event"], x["source_prefix"]
        dst, fallback = render(plans[e], bank, n)
        impacts.append(dict(event=e, role=x["role"], **sensitivity(dst, fallback)))
        video = layered.entry.rev.convert(dst, "rgb24", "yuv420p", PIXELS)
        wave, omitted = sound_prefix(waves[x["request"]], n)
        visuals[e] = [sha(f) for f in video]
        inputs[e] = cv.stack_keys(plans[e], lookup)[:n]
        omitted_clocks = card.CUT - n
        check(x["distinct_stack_inputs"] == card.CUT and omitted_clocks == (185 if x["role"] == "result" else 0),
              "unresolved source timing")
        x.update(omitted_phase_combinations=omitted_clocks, lost_source_addresses=0)
        audio[e] = [sha(y) for y in wave.reshape(n, SPF, 2)]
        pixels[e], mix[e] = video, wave
        x.update(omitted_samples=omitted, exact_zero_tail=True, video_sha256=sha(video), pcm_sha256=sha(wave))
        del dst, fallback
    del bank
    order = list(visuals)
    identical = prefix_map(order, visuals, audio, inputs)
    pairs = []
    for a, b in combinations(order, 2):
        l, r, count = longest(visuals[a], visuals[b])
        la, ra, n = longest(list(zip(visuals[a], audio[a])), list(zip(visuals[b], audio[b])))
        pairs.append(dict(left=a, right=b, video=count, l=l, r=r, av=n, la=la, ra=ra))
    check(len(pairs) == 595 and len({x["video_sha256"] for x in cards}) == 35, "repeated picture program")
    chunks, se, display = [], [], []
    cursor = 0
    for x in cards:
        e = x["event"]
        offset, donor = identical[e]
        data, samples = pixels[e][offset:], mix[e][offset*SPF:]
        check(not donor or np.array_equal(pixels[e][:offset], pixels[donor][:offset]) and
              np.array_equal(mix[e][:offset*SPF], mix[donor][:offset*SPF]), "unequal prefix")
        display.append(dict(event=e, role=x["role"], request=x["request"], shared_with=donor,
                            shared_frames=offset, start_frame=cursor, end_frame_exclusive=cursor+len(data),
                            source_frames=len(pixels[e]), samples=len(samples), omitted_exact_zero=x["omitted_samples"],
                            picture_sha256=sha(data), sound_sha256=sha(samples)))
        chunks.append(data)
        se.append(samples)
        cursor += len(data)
    expected = sum(int(x["candidate_repeated_input_ticks"]) for x in prior if x["same_se"] == "True")
    total = sum(row["shared_frames"] for row in display)
    check(total == expected == 422 and cursor == 7553 and
          all(not x["shared_frames"] for x in display if x["role"] == "result"), "different A/V trim")
    merged = np.concatenate(chunks)
    pcm = np.concatenate(se)
    unique = {z for e in order for z in zip(visuals[e], audio[e])}
    retained = {z for e in order for z in list(zip(visuals[e], audio[e]))[identical[e][0]:]}
    check(retained == unique and len(unique) == len(merged) and len(pcm) == len(merged)*SPF and
          len(impacts) == 35 and all(x["line_frames"] == x["changed"] for x in impacts) and
          Counter((x["role"], x["shared_frames"]) for x in display) ==
          {("entry", 0): 2, ("entry", 52): 2, ("entry", 53): 6, ("result", 0): 25},
          "missing display or audio")
    stats = dict(native_size="416x232", events=len(display), groups=len(groups), layers=155, sources=68,
                 branch="valid destination with linked GL screen program", source_ticks=7975, shared_prefix=total,
                 retained_ticks=cursor, av_signatures=len(unique), peak=float(np.abs(pcm).max()),
                 scheduled_ticks=card.CUT*len(cards), omitted_phase_combinations=sum(
                     x["omitted_phase_combinations"] for x in cards), full_phase_coverage=False,
                 all_source_addresses_before_prefix_trim=True,
                 video_sha256=sha(merged), pcm_sha256=sha(pcm), longest_shared_video=max(x["video"] for x in pairs),
                 longest_shared_av=max(x["av"] for x in pairs), affected_ticks=sum(x["changed"] for x in impacts),
                 visible_delta_ge8=sum(x["ge8"] for x in impacts), line_ticks=sum(x["line_frames"] for x in impacts),
                 omitted_exact_zero_samples=sum(x["omitted_samples"] for x in cards), source_modified=False,
                 edits_are_editorial=True, runtime_exact=False, playback_verified=False, media_changes=0, approved=False)
    out = card.cz.br.speech.previous.policy.outputs(stats, pins, IMPACT=impacts, GROUPS=groups, CARDS=cards,
                                                   SEGMENTS=display, PAIRS=pairs)
    return out, merged, pcm, groups, display, stats


def examine(root):
    return build(root)[0]


def run(root, mode):
    dest, out = root/OUT, examine(root)
    if mode == "save" and not dest.exists():
        with TemporaryDirectory(dir=root, prefix="screen_cards_") as td:
            folder = Path(td)/OUT
            folder.mkdir()
            history.save(folder, out)
            check(not dest.exists(), "concurrent report")
            folder.rename(dest)
    if mode != "preflight":
        check(not dest.is_symlink() and dest.resolve(strict=True).parent == root and
              set(dest.iterdir()) == {dest/k for k in out} and
              all(not (dest/k).is_symlink() and (dest/k).read_bytes() == v for k, v in out.items()), "drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
