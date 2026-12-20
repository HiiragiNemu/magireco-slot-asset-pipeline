"""Separate ac7205 native entry timing from v440 visual aliases and measure the held AAC."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_delivery_branch_audio as base
from .audit_final_media_history import check, sha

geo, fam, stages, audio = base.geo, base.fam, base.stages, base.audio
OUT = "native416_news_route_clocks_v562_20261216"
V320 = ("native416_scene_clocks_v320_20261213", "98471737118648D1548099B7599E5C4BCD93FDD22DA79BD40E497B705D8CC436")
V365 = ("native416_ac7205_news_paths_v365_20261213", "7F3A36E36A3861AE68B6210EC994B745C3BF1F64F7BA2853CFC6DB6F6D834A5A")
V366 = ("native416_ac7205_shared_dialogue_v366_20261213", "B8BCF821DB044233D179502B912942BDF5A1E3C301C081D18579F1342EAAB296")
V440 = ("native416_ac7205_recut_boundaries_v440_20261214", "A65DA294977FD59DDF2A9C567C7EA9A62C58338FAF5783EF91F42EAD95068CCF")
SPF = base.SPF
INTRO = "ac7205_007"
DEFER = "ac7205_018"


def source_clock(item, hosts):
    bus = item["volume_bus"]
    check(bus in {"VOICE", "SE"} and item["strict_no_bgm_disposition"] == "RETAIN_VERIFIED_"+bus, "bus gate")
    if bus == "SE":
        check(item["timing_evidence"] == "official_event_audio_component_event_global_start", "effect start")
        return item["start_ms"]*48
    check(item.get("event_global_start_resolved") is True and
          item["timing_scope"] == "event_global_exact_parent_scene_and_child_callback" and
          item["timing_evidence"] == "runtime_parent_scene_z2d_start_plus_exact_child_callback_frame_0" and
          int(hosts[item["z2d_name"]]["start"]) == item["event_global_start_frame"], "unbound parent")
    return item["event_global_start_frame"]*SPF


def entries(rows):
    d = {(r["event"], r["request"]): r for r in rows}
    check(len(d) == len(rows), "repeat request within event")
    return d


def evidence(root, pins, refs, hosts, calls, excluded):
    paths = {Path(p).stem: (Path(p), h) for p, h in refs.items() if Path(p).parent.name == "events" and
             Path(p).stem.startswith("ac7205_") and Path(p).suffix == ".json"}
    check(len(paths) == len(hosts) == 21 and paths.keys() == hosts.keys(), "not the same event inventory")
    todo, missing, pages = calls.copy(), excluded.copy(), {}
    for e, (path, h) in sorted(paths.items()):
        doc = geo.pinned(pins, path, h)
        gate = doc["strict_no_bgm_sound_bus_contract"]
        check(doc["event"] == e and doc["native_dimensions"] == dict(width=416, height=232)
              and gate["status"] == "PASS" and gate["excluded_buses"] == ["BGM"], "changed scope")
        for z in gate["excluded_occurrences"]:
            t = missing.pop((e, z["request_id"]))
            check(z["volume_bus"] == "BGM" and z["disposition"] == "EXCLUDE_VERIFIED_BGM" and
                  t["status"] == "EXCLUDE_BGM" and z["request_id"] == "226" and z["sound_id"] == int(t["sound"])
                  and z["start_ms"] == int(t["start_ms"]), "music retention")
        for z in doc["audio"]:
            key = e, z["request_id"]
            s = todo.pop(key)
            a = source_clock(z, hosts[e])
            check(s["bus"] == z["volume_bus"] and int(s["sound"]) == z["sound_id"] and
                  int(s["local"]) == a, "different local clock")
            if s["bus"] == "VOICE":
                page, = doc["subtitles"]
                check(page["event_global_start_resolved"] and page["voice_request_id"] == key[1]
                      and page["z2d_name"] == z["z2d_name"] and page["event_global_start_frame"]*SPF == a
                      and base.cut.first(page["start_ms"]) == a//SPF, "page identity mismatch")
                pages[key] = base.cut.first(page["end_ms"])
    check(not todo and not missing and len(pages) == 9, "unreconciled inputs")
    return pages


def extent(wave, first):
    check(first > 0, "source starts outside parent")
    if first >= len(wave):
        return dict(kind="INSIDE", outside=0, signal_end=0, active=0, peak=0.)
    tail = wave[first:]
    check(np.isfinite(tail).all(), "invalid PCM")
    nonzero = np.flatnonzero(tail.any(axis=1))
    active = base.held.ledger.tails.audio.window_power(tail)["active"] if len(tail) >= 480 else 0
    kind = "ACTIVE" if active else "NONZERO" if len(nonzero) else "ZERO"
    return dict(kind=kind, outside=len(tail), signal_end=int(nonzero[-1])+1 if len(nonzero) else 0,
                active=active, peak=float(np.abs(tail).max()))


def measure(calls, cuts, pages, projection, pcm, track):
    def layer(t):
        return int(t["sample"]), pcm(t["sha256"])[:int(t["samples"])]

    sources, windows = {}, []
    check(projection.keys() == calls.keys(), "cue coverage")
    for (e, q), z in calls.items():
        w = pcm(z["sha256"])
        x = projection[e, q]
        frames = int(cuts[e]["cut_frames"])
        start, used = layer(z)
        local = int(z["local"])
        check(x["sha256"] == z["sha256"] and x["pcm_sha256"] == sha(w) and x["bus"] == z["bus"] and
              len(w) == int(x["total_samples"]) == int(z["eos"]) and int(x["old_sample"]) == start and
              len(used) == int(x["old_length"]), "source or mix changed")
        first = frames*SPF-local
        m = extent(w, first)
        sources[e, q] = dict(event=e, request=q, bus=z["bus"], sha256=z["sha256"], local=local,
                             cut_frames=frames, samples=len(w), old_kept=len(used), page_end=pages.get((e, q)),
                             caption_over=max(0, pages.get((e, q), 0)-frames), **m)
        if z["bus"] == "VOICE" or m["kind"] == "ACTIVE":
            check(len(used) == len(w), "active tail missing in old clock")
            others = [layer(y) for y in calls.values() if y["event"] == e and y != z]
            for label, a in [("VOICE", 0), ("PAST_CUT", first)]:
                if label == "VOICE" and z["bus"] != "VOICE" or label == "PAST_CUT" and not m["active"]:
                    continue
                fit = audio.fifo.fit(track, start+a, start+len(w), (start, w), others)
                check(fit["cosine"] > .95 and abs(fit["negative_gain"]) < .001, "missing held source")
                windows.append(dict(event=e, request=q, region=label, start=start+a, end=start+len(w), **fit))
    return sources, windows


def route(row, aliases, events):
    native = row["native"].split("|")
    check(len(native) == len(set(native)) and set(native) <= set(events) | {DEFER} and
          (DEFER not in native or native[-1] == DEFER), "unknown or repeated node")
    retained = [e for e in native if e != DEFER]
    check("|".join(retained) == row["retained"] and row["terminal_deferred"] == str(DEFER in native),
          "lost or imported endpoint")
    projected = []
    for e in retained:
        projected.extend([INTRO, aliases[e]] if e in aliases else [e])
    for i, (e, sel) in enumerate(zip(native, row["selectors"].split("|"), strict=True)):
        if e == DEFER:
            continue
        successor = native[i+1] if i+1 < len(native) else ""
        mode = "STANDALONE" if e == INTRO else "EMBEDDED" if e in aliases else "BODY"
        yield dict(row=row["row"], position=i, selector=sel, event=e, successor=successor, mode=mode,
                   projection="|".join(projected), native=row["native"])


def pair_checks(pairs, effects, hosts, sites, chapter):
    intro = "ac7205_news_1on_kok_L_dounyuu"
    source = sites[INTRO, "10390"]
    check(int(chapter["end_frame_exclusive"])-int(chapter["start_frame"]) == 77 and
          77*SPF-source["samples"] == 901, "unexpected projected gap")
    results = []
    for t in pairs:
        e, other, q = t["prefixed"], t["direct"], t["request"]
        node, voice, direct = hosts[e][intro], sites[e, q], sites[other, q]
        a = sites[e, "10390"]
        check(node["sha256"] == hosts[INTRO][intro]["sha256"] and node["frames"] == "20"
              and node["start"] == "0" and a["sha256"] == source["sha256"] and a["local"] == source["local"] == 0
              and voice["sha256"] == direct["sha256"] == t["voice_sha256"] and
              voice["local"]-direct["local"] == 20*SPF, "mixed entry clocks")
        for y in effects:
            if y["prefixed"] != e:
                continue
            fx, fx2 = sites[e, y["request"]], sites[other, y["request"]]
            delta = fx["local"]-fx2["local"]-20*SPF
            check(y["direct"] == other and y["sha256"] == fx["sha256"] == fx2["sha256"] and
                  int(y["after_align_samples"]) == delta and a["samples"]-20*SPF ==
                  int(y["intro_overlap_samples"]) == 90299, "different sound context")
            results.append(dict(event=e, direct=other, voice=q, shared_voice_sha=voice["sha256"],
                                intro_with_body=a["samples"]-20*SPF, intro_with_voice=a["samples"]-voice["local"],
                                effect=y["request"], aligned_delta=delta, complete_av_alias=False))
    check(len(results) == len(effects) == 5, "unmatched effect")
    return results


def build(root):
    pins = {}
    cues, blocked, files = geo.readback(root, pins, base.held.OUT, base.V559, ["CUES.csv", "EXCLUDED.csv", "FILES.csv"])
    routes, = geo.readback(root, pins, *V365, ["ROUTES.csv"])
    pairs, = geo.readback(root, pins, *V366, ["PAIRS.csv"])
    cuts, layers = geo.readback(root, pins, *V320, ["CUTS.csv", "HOSTS.csv"])
    refs, old, effects, prev, chapters = geo.readback(root, pins, *V440,
                                                     ["INPUTS.json", "AUDIO.csv", "EFFECTS.csv", "ROUTES.csv", "CHAPTERS.csv"])
    cuts = geo.keyed([z for z in cuts if z["family"] == "ac7205" and z["event"] != DEFER], "event")
    check(all(z["cut_offset"] == "0" and z["role"] == "primary" for z in cuts.values()), "not a single primary cut")
    hosts = {e: geo.keyed([z for z in layers if z["event"] == e], "host") for e in cuts}
    selected = [z for z in files if z["group"] == "1"]
    for z in selected:
        path = Path(z["path"])
        geo.history.link(pins, path, z["sha256"])
        check(z["hold"] == "True" and z["upload"] == "False" and path.samefile(z["delivery"])
              and base.clock.stream_sha(path, "a:0") == z["aac"], "not held or stale audio")
    check(len(selected) == 3 and len({z["aac"] for z in selected}) == 1, "different editions")
    none, = [z for z in selected if z["edition"] == "none"]
    calls = entries([z for z in cues if z["group"] == "1"])
    excluded = entries([z for z in blocked if z["group"] == "1"])
    pages = evidence(root, pins, refs, hosts, calls, excluded)
    pcm, _, _ = audio.fifo.sound_bank(root, pins)
    sites, windows = measure(calls, cuts, pages, entries(old), pcm, base.clock.audio(Path(none["path"])))
    links = pair_checks(pairs, effects, hosts, sites, geo.keyed(chapters, "event")[INTRO])
    aliases = {p["prefixed"]: p["direct"] for p in pairs}
    nodes, refs, exclusions, offsets = [], [], [], []
    previous = geo.keyed(prev, "row")
    check([s["row"] for s in routes] == list(map(str, range(98))), "route coverage")
    for row in routes:
        prior = previous[row["row"]]
        for part in route(row, aliases, cuts):
            e = part["event"]
            check(prior["original"] == row["retained"] and prior["proposed_visual_units"] == part["projection"]
                  and prior["exact_audio_claim"] == "False", "visual projection only")
            nodes.append(part)
            site = {k: part[k] for k in ("row", "position", "selector", "successor")}
            refs.extend(site | t for t in sites.values() if t["event"] == e)
            exclusions.extend(site | t for t in excluded.values() if t["event"] == e)
            offsets.extend(site | t for t in links if t["event"] == e)
    counts = Counter(z["kind"] for z in refs)
    modes = Counter(z["mode"] for z in nodes)
    voices = [z for z in sites.values() if z["bus"] == "VOICE"]
    check(len(nodes) == 278 and modes["STANDALONE"] == 18 and modes["EMBEDDED"] == 56 and
          len(refs) == 466 and len(exclusions) == 18 and Counter(t["aligned_delta"] for t in offsets) == {640: 56, 352: 8}
          and counts == dict(ACTIVE=44, ZERO=20, NONZERO=98, INSIDE=304), "unexpected route totals")
    check({(t["event"], t["caption_over"], t["outside"]) for t in voices if t["caption_over"] or t["outside"]} ==
          {("ac7205_010", 11, 13519)} and len(windows) == 13, "unreviewed voice boundary")
    summary = dict(group=1, routes=len(routes), nodes=len(nodes), modes=modes, clocks=len(refs),
                   source_positions=len(sites), excluded_bgm=len(exclusions), tails=counts, voice_sites=len(voices),
                   unique_voices=len({z["sha256"] for z in voices}), voice_refs=sum(t["bus"] == "VOICE" for t in refs),
                   active_after_cut=sum(t["active"] > 0 for t in sites.values()),
                   min_tail_fit=min(z["cosine"] for z in windows if z["region"] == "PAST_CUT"),
                   min_voice_fit=min(z["cosine"] for z in windows if z["region"] == "VOICE"),
                   render_allowed=False, human_approved=False, upload=False, still_held=True, media_changed=False,
                   scope="Nominal primary cut vs exact source and held edition. Not a game stop or carry observation. "
                         "018 deferred; no new successor derived from the visual projection.")
    return stages.policy.outputs(summary, pins, NODES=nodes, REFERENCES=refs, EXCLUDED=exclusions, EFFECTS=offsets,
                                 SITES=list(sites.values()), FIT=windows, FILES=selected)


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
