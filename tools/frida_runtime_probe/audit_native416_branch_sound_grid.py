"""Rehearse ordered dialogue, captions, and effects, not a new media release."""
import argparse
import hashlib
import subprocess
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_native416_button_continuity as bc
from . import repair_ac4902_exact_slot_aliases as slots
from .audit_final_media_history import check, sha

geo, history, ass, br = bc.geo, bc.history, bc.ass, bc.br
clock, head, SPF = br.clock, br.head, br.SPF
OUT = "native416_branch_sound_grid_v379_20261213"
V378 = "0642BA7A0A72DFB083E33C52E3B5778A897E4BC0927920855109D84565356F4B"
PLAN = slots.PLANS/"native416_sample_clock_v265_20261212.json"
BASE = slots.PLANS/"native416_authoritative_longform_review_hub_v12_20261212.json"
# event identities, requests before event deduplication, excluded music, units, frames, audible cues, pages
SCOPE = {25: (21, 40, 1, 18, 3933, 34, 15), 26: (64, 148, 1, 48, 19079, 112, 40),
         27: (205, 393, 21, 220, 35654, 421, 56)}


def unit(row):
    return row.get("unit_id", row["event"])


def cue_key(n, q, pins):
    ref = q["official_source"]
    path = Path(ref["path"])
    digest = history.link(pins, path, ref.get("sha256"))
    check(q["ogg_name"] == path.name and path.name.startswith(f"snd_{q['sound_id']:05d}_") and
          path.stat().st_size == ref["size_bytes"], "unbound Ogg")
    if q["volume_bus"] == "BGM":
        check((q["request_id"], q["sound_id"], q["volume_kind_value"]) == (226, 551, 0) and
              q["strict_no_bgm_disposition"] == "EXCLUDE_EXACT_BGM_BUS" and
              q["timing_evidence"] == "official_event_audio_component_event_global_start_ms",
              "undocumented exclusion")
        start = q["start_ms"]*48
    else:
        check(q["strict_no_bgm_disposition"] == "RETAIN_VERIFIED_"+q["volume_bus"], "cue not retained")
        start = head.start(q, "ac4901") if n == 27 else clock.start_sample(q)
    return q["request_id"], q["sound_id"], q["volume_bus"], start, digest


def caption_key(x):
    return x["voice_request_id"], x["start_frame"], x["end_ms"], x["ja"], x["zh"]


def certify(n, auth, route, parts, binary, pins):
    rows, music, subs = auth["retained_audio_rows"], auth["excluded_audio_rows"], auth["subtitle_cues"]
    aliases = geo.keyed(route["canonicalization"], "event")
    events = geo.keyed(auth["event_presentations"], "event")
    expected = SCOPE[n]
    check(set(events) == set(aliases) == {e for r in route["routes"] for e in r["event_sequence"]} and
          (len(aliases), len(rows), len(music)) == expected[:3] and len(parts) == expected[3] and
          {x["canonical_event"] for x in aliases.values()} == {q["event"] for q in parts.values()},
          "wrong audio scope")
    check(all(x["volume_bus"] in ("SE", "VOICE") for x in rows)
          and all(x["volume_bus"] == "BGM" for x in music), "bus leak")
    all_rows = rows+music
    build, buses = clock.read_sound_divide_values(binary, {q["sound_id"] for q in all_rows})
    check(build == "a1aceffc5be1f2380cdcd9af4d8f9764ac2bf40b" and
          all(clock.VOLUME_BUS[buses[x["sound_id"]]] == x["volume_bus"] for x in all_rows),
          "wrong sound divide table")
    originals, excluded, captions = defaultdict(list), defaultdict(list), defaultdict(list)
    for seq, index in ((rows, originals), (music, excluded)):
        for q in seq:
            check(q["event"] in aliases, "orphan sound")
            index[q["event"]].append(cue_key(n, q, pins))
    for x in subs:
        check(x["event"] in aliases, "orphan caption")
        captions[x["event"]].append(caption_key(x))
    result = []
    for e, q in aliases.items():
        canonical = q["canonical_event"]
        check(aliases[canonical]["canonical_event"] == canonical and
              events[e]["retained_audio_occurrences"] == len(originals[e]) and
              events[e]["excluded_bgm_occurrences"] == len(excluded[e]) and
              all(idx[e] == idx[canonical] for idx in (originals, excluded, captions)),
              "cue or caption alias mismatch")
        check(Counter(x[0] for x in originals[e] if x[2] == "VOICE") ==
              Counter(x[0] for x in captions[e]), "dialogue count drift")
        result.append(dict(group=n, event=e, mapped=canonical, alias=canonical != e, cues=len(originals[e]),
                           captions=len(captions[e]), excluded=len(excluded[e]),
                           audio_text_sha=bc.fingerprint([originals[e], excluded[e], captions[e]]),
                           picture_equivalence_proven=False))
    for p in parts.values():
        event = p["event"]
        check(all(x["event"] == event for x in p["retained_audio"]+p["subtitles"]) and
              [cue_key(n, q, pins) for q in p["retained_audio"]] == originals[event] and
              [caption_key(x) for x in p["subtitles"]] == captions[event], "unit content drift")
    return result, originals


def reproduce(n, root, plan, chapters, evidence, pins):
    f = bc.FAMILIES[n]
    if n == 27:
        history.link(pins, head.history.PLAN, head.BASE)
        pcm, trace = head.mix(head.base_groups(root)[f], root)
        head.validate_trace(f, trace)
        for path, digest in trace["sources"].items():
            history.link(pins, Path(path), digest)
    else:
        for ref in plan["families"][f].values():
            history.link(pins, Path(ref["path"]), ref["sha256"])
        pcm, trace = clock.mix(plan, f, dict(chapters=chapters), {}, SCOPE[n][4])
        if n == 26:
            history.link(pins, BASE, slots.V12)
            group = slots.read_plan(BASE)["groups"][25]
            check(group["review_group_id"] == "ac4902_exhaustive_native416_v265" and
                  group["evidence"]["sha256"] == evidence["source_evidence"]["sha256"], "wrong slot parent")
            direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", br.sc.DIRECT)
            trace = slots.Repair(Path(direct["apk"])).apply(pcm, trace, chapters, group)
    check(trace == {k: v for k, v in evidence["mix"].items() if k != "window_qa"} and
          pcm.shape == (SCOPE[n][4]*SPF, 2) and sha(pcm) == trace["pcm_sha256"], "PCM replay drift")
    return pcm, trace


def retime(chapters, grid, pcm, cues, pages):
    # ac4901_091 is a shared event but has 18 distinct predecessor-bound units.
    keyed = [dict(x, event=unit(x)) for x in chapters]
    names = {unit(x): x["event"] for x in chapters}
    check(len(names) == len(keyed) == len(grid) and
          all(names[x["unit"]] == x["event"] for x in pages), "unbound unit")
    for x in chapters:
        prior = x.get("underlay_event")
        if prior or "@" in unit(x):
            check(isinstance(prior, str) and prior, "missing predecessor identity")
            check(unit(x) == x["event"]+"@"+prior, "wrong predecessor")
    order = [x["unit"] for x in sorted(grid, key=lambda x: int(x["proposed_position"]))]
    out, clips, text = br.relocate(order, keyed, pcm, cues, [dict(x, event=x["unit"]) for x in pages])
    lookup = geo.keyed(grid, "unit")
    old = {q["event"]: j for j, q in enumerate(keyed, 1)}
    digest = hashlib.sha256()
    for j, item in enumerate(out, 1):
        u = item["event"]
        q = lookup[u]
        check(q["approved"] == "False" and old[u] == int(q["old_position"]) and
              j == int(q["proposed_position"]) and
              all(item[k] == int(q[v]) for k, v in (("old_start", "old_start"), ("old_end", "old_end"),
                  ("start_frame", "proposed_start"), ("end_frame_exclusive", "proposed_end"))),
              "wrong edit coordinates")
        if "@" in u:
            check(j > 1 and out[j-2]["event"] == u.split("@")[1], "detached underlay")
        digest.update(pcm[item["old_start"]*SPF:item["old_end"]*SPF])
    page_map = geo.keyed(pages, "page")
    for x in text:
        src = page_map[x["original_page"]]
        check(x["event"] == src["unit"], "misplaced speech")
        x.update(ja=src["ja"], zh=src["zh"], recording=src["recording"])
    text.sort(key=lambda q: q["start"])
    check(all(x["end"] <= y["start"] for x, y in zip(text, text[1:])), "unplanned overlap")
    for rows in (out, clips, text):
        for q in rows:
            q.update(unit=q["event"], event=names[q["event"]])
    return out, clips, text, digest.hexdigest().upper()


def verify_slots(trace, chapters, clips, text):
    by_unit = geo.keyed(chapters, "unit")
    windows = []
    for pair in trace["exact_pcm_aliases"]:
        e = pair["event"]
        bound = by_unit[e]
        offset = pair["destination_sample"]-bound["old_start"]*SPF
        start = bound["start_frame"]*SPF+offset
        check(pair["samples"] == 100884 and pair["channel"] == 48 and pair["csl_slot"] == 49 and
              [(pair[k]["request_id"], pair[k]["sound_id"])
               for k in ("kept", "omitted")] == [(892, 3123), (894, 3126)] and
              [(x["request"], x["start"], x["end"]) for x in clips
               if x["unit"] == e and x["sound"] in (3123, 3126)] == [(892, start, start+100884)],
              "sound alias not preserved")
        windows.append(dict(unit=e, kept=892, omitted=894, channel=48, slot=49, start=start, end=start+100884))
    check([(x["unit"], x["start"]) for x in windows] ==
          [("ac4902_059", 2292800), ("ac4902_060", 2553600), ("ac4902_072", 25990400)] and
          sum(x["sound"] == 3126 for x in clips) == 13, "wrong removal scope")
    special = [(x["unit"], x["start"], x["end"], x["ja"], x["zh"]) for x in text if x["request"] == 8340]
    check(special == [(e, s, s+30, "黒羽：くそっ！", "黑羽：可恶！")
                      for e, s in (("ac4902_003", 520), ("ac4902_059", 1512))], "speaker scope")
    return windows


def compare_track(path, pcm, chapters):
    """One lossless read of decoded AAC per family after bitstream identity checks across editions."""
    stats = {}
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
           "-map", "0:a:0", "-ar", "48000", "-ac", "2", "-f", "f32le", "-"]
    with tempfile.TemporaryFile() as errors, subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errors) as p:
        try:
            for item in chapters:
                a, b = item["start_frame"]*SPF, item["end_frame_exclusive"]*SPF
                data = p.stdout.read((b-a)*8)
                check(len(data) == (b-a)*8, "truncated final sound")
                target = pcm[a:b].astype(np.float64)
                decoded = np.frombuffer(data, dtype="<f4").reshape(-1, 2).astype(np.float64)
                xx, yy = (np.sum(x*x) for x in (target, decoded))
                check(np.isfinite(xx+yy), "nonfinite output")
                value = float(np.sum(target*decoded)/np.sqrt(xx*yy)) if xx and yy else None
                check(not xx or (value is not None and value > 0.9), "inconsistent chapter waveform")
                stats[unit(item)] = dict(aac_cosine=round(value, 8) if value is not None else "",
                                         decoded_peak=round(float(np.abs(decoded).max()), 8))
            padding = p.stdout.read(8193)
            check(len(padding) < 8192 and len(padding) % 8 == 0, "unbounded AAC tail")
            check(p.wait(timeout=15) == 0, "AAC decode failed")
        finally:
            if p.poll() is None:
                p.kill()
    return stats, len(padding)//8


def check_mix(n, chapters, clips, originals, windows):
    by_unit = geo.keyed(chapters, "unit")
    audible = defaultdict(list)
    for x in clips:
        c = by_unit[x["unit"]]
        check(c["start_frame"]*SPF <= x["start"] < x["end"] <= c["end_frame_exclusive"]*SPF,
              "cue escaped its chapter")
        audible[x["unit"]].append((x["request"], x["sound"], x["bus"],
                                   x["start"]-c["start_frame"]*SPF, x["source"]))
    for c in chapters:
        src = originals[c["event"]]
        if c["unit"] in {x["unit"] for x in windows}:
            check(n == 26 and sum(x[:2] == (894, 3126) for x in src) == 1, "unexpected dual slot")
            src = [x for x in src if x[:2] != (894, 3126)]
        check(src == audible[c["unit"]], "wrong source, order, offset or count")
    paired, offsets = 0, []
    for c in chapters:
        per = [x for x in clips if x["unit"] == c["unit"]]
        if any(x["sound"] in (1005, 1036) for x in per):
            pair = [(x["sound"], x["start"]-c["start_frame"]*SPF) for x in per if x["sound"] in (1005, 1036)]
            check(pair == [(1005, 34080), (1036, 34512)], "lost 9ms separation")
            paired += 1
        for x in per:
            if x["sound"] == 8186:
                voice, = [q for q in per if q["bus"] == "VOICE"]
                offsets.append((c["unit"], x["start"]-voice["start"]))
    check(paired == {25: 1, 26: 1, 27: 19}[n] and
          offsets == ([("ac4902_004", 320), ("ac4902_061", 320)] if n == 26 else []), "sample grid drift")
    return paired


def button_tails(n, buttons, chapters, clips, captions, pcm):
    result = []
    scope = [q for q in buttons if int(q["group"]) == n]
    for c in chapters:
        u = c["unit"]
        linked = [q for q in scope if q["unit"] == u]
        if not linked:
            continue
        cut, = {int(q["button_cut_frames"]) for q in linked}
        base = c["start_frame"]
        start = c["old_start"]
        length = c["old_end"]-start
        sounds = [q for q in clips if q["unit"] == u]
        page, = [q for q in captions if q["unit"] == u]
        check(cut in (84, 96) and cut <= length and
              sorted(q["bus"] for q in sounds) == ["SE", "VOICE"], "unexpected button")
        tail = pcm[(start+cut)*SPF:(start+length)*SPF]
        audio_end = max(x["end"] for x in sounds)-base*SPF
        text_end = page["end"]-base
        check(0 < audio_end <= cut*SPF and 0 < text_end <= cut and not tail.any(), "nonempty button tail")
        signature = bc.fingerprint([[(q["source"], q["bus"], q["start"]-base*SPF, q["end"]-base*SPF)
                                     for q in sounds], page["ja"], page["zh"], page["start"]-base, text_end])
        result.append(dict(group=n, unit=u, routes=len(linked), start=base, frames=length, button_frames=cut,
                           audio_end_sample=audio_end, text_end=text_end, tail_frames=length-cut,
                           tail_start=base+cut, tail_end=base+length, signature=signature,
                           resolved_background=False, cut_permitted=False))
    check(sum(x["routes"] for x in result) == len(scope), "button lost during remap")
    return result


def classify_tail(a, b, c, cut, underlay, clone):
    """Keep graph-level repeats distinct from compression noise in the actual release."""
    check(1 <= cut < len(a) and a.shape == b.shape == c.shape and
          a.shape[1] == br.old.FRAME and not (clone and underlay), "unpaired tail")
    revised = b[cut:]
    check(np.all(revised == revised[0]), "unexpected ordinal motion")
    prior, shown = a[cut:], c[cut:]
    if clone:
        check(np.all(prior == a[cut-1]) and np.array_equal(revised[0], b[cut-1]) and
              revised[0, :br.old.PIXELS].max() > 20, "not an authored graph clone")
        kind = "CLONED_BUTTON"
    else:
        check(len(prior) > 1 and not np.array_equal(prior[0], revised[0]) and
              np.all(prior[1:] == revised[0]) and not np.array_equal(b[cut-1], revised[0]),
              "unexpected PTS residual")
        clear = revised[0, :br.old.PIXELS].max() <= 20
        check(bool(clear) != bool(underlay), "wrong prior base")
        if clear:
            check(br.old.clear_start(c) == cut+1, "final clear time drift")
        kind = "FROZEN_PRIOR" if underlay else "CLEAR"
    return dict(graph_tail=kind, extra_pts_ticks=int(not clone), old_tail_sha=sha(prior),
                ordinal_tail_sha=sha(revised), actual_tail_sha=sha(shown),
                coded_tail_distinct=len(set(map(sha, shown))),
                final_dark_frames=int((shown[:, :br.old.PIXELS].max(axis=1) <= 20).sum()))


def recheck_video(root, n, path, parts, chapters, rows, units, clocks, pins):
    # Read each held none version once. The v370 hash is for each chapter, not the aggregate stream.
    targets = geo.keyed(rows, "unit")
    with br.old.published(path) as stream:
        for chapter in chapters:
            key = unit(chapter)
            ref = units[key]
            count = int(ref["frames"])
            check(chapter["start_frame"] == int(ref["start"]) and
                  chapter["end_frame_exclusive"]-chapter["start_frame"] == count, "stale chapter")
            raw = stream.read(count*br.old.FRAME)
            check(sha(raw) == ref["published_sha"], "release picture drift")
            if key not in targets:
                continue
            row = targets[key]
            row.update(graph_tail="NONE", extra_pts_ticks=0, old_tail_sha="", ordinal_tail_sha="",
                       actual_tail_sha="", coded_tail_distinct=0, final_dark_frames=0)
            if not row["tail_frames"]:
                continue
            part = parts[key]
            log = Path(ref["command"])
            paths = br.old.inspect_layers(n, key, part, root, pins, {}, [])
            errors = {p for p in paths if int(clocks[pins[str(p)]]["demux_errors"])}
            offset = int(ref["retained_previous_underlay"])
            graph = br.old.rebuild(n, part, parts)
            br.old.compare_log(log, graph, paths, pins)
            fixed = br.old.ordinal(graph, len(paths), offset)
            check(sha(graph.encode()) == ref["old_graph_sha"] and
                  sha(fixed.encode()) == ref["ordinal_graph_sha"], "clock policy drift")
            if offset:
                base = log.parents[2]/"intermediate/units"/(part["underlay_unit_id"]+".nut")
                check(base.resolve(strict=True).is_relative_to(root), "detached underlay")
                history.link(pins, base)
                paths.insert(0, base)
            old = br.old.render(paths, graph, count, errors)
            aligned = br.old.render(paths, fixed, count, errors)
            check(sha(old) == ref["old_yuv_sha"] and sha(aligned) == ref["ordinal_yuv_sha"], "changed pictures")
            actual = np.frombuffer(raw, np.uint8).reshape(count, br.old.FRAME)
            clone = part.get("visual_frames", count) < count
            row.update(classify_tail(old, aligned, actual, row["button_frames"], offset, clone))


def audit(root):
    pins = {}
    primary, index = ass.indexes(root, pins)
    media_refs, = geo.readback(root, pins, ass.OUT, br.old.V369, ["MEDIA.csv"])
    buttons, = geo.readback(root, pins, bc.OUT, V378, ["BUTTONS.csv"])
    units_v370, sources = geo.readback(root, pins, br.old.OUT, bc.bg.states.V370,
                                      ["UNITS.csv", "SOURCE_CLOCKS.csv"])
    media_clock = geo.keyed(sources, "sha256")
    edits, = geo.readback(root, pins, bc.rel.OUT, bc.V376, ["EDIT_PLAN.csv"])
    plan = geo.pinned(pins, PLAN, slots.V265)
    binary = Path(plan["binary"]["path"])
    history.link(pins, binary, geo.duo.abi.GAME)
    families, events, grid, audio, captions, tails, media, windows = [], [], [], [], [], [], [], []
    lengths = {}
    for n, spec in SCOPE.items():
        f = bc.FAMILIES[n]
        files, _, pages, current, report, evidence, original, scripts = ass.prepare(root, n, primary, index,
                                                                                 pins, lengths)
        for name, data in files.items():
            history.link(pins, root/ass.OUT/name, sha(data))
        paths, checked = ass.check_media(current, report, evidence, original, pins)
        check(set(paths) == {"ja", "zh", "none"} and len(checked) == 3 and
              {x["sha256"] for x in checked} == {x["sha256"] for x in media_refs if x["family"] == f},
              "unverified release")
        media.extend(checked)
        folder = scripts["ja"].parent
        path = folder/"PRODUCTION_MANIFEST.json"
        doc = geo.pinned(pins, path, pins[str(path)])
        path = folder/("UNIT_MANIFESTS.json" if n == 27 else "EVENT_MANIFESTS.json")
        parts = geo.pinned(pins, path, pins[str(path)])
        auth, route = [ass.ref(pins, doc["inputs"][k+"_authority"]) for k in ("audio", "route")]
        check(auth["family"] == route["family"] == doc["family"] == f, "wrong family")
        rows, expected = certify(n, auth, route, parts, binary, pins)
        events.extend(rows)
        chapters = doc["chapters"]
        pcm, trace = reproduce(n, root, plan, chapters, evidence, pins)
        decoded, padding = compare_track(paths["none"], pcm, chapters)
        proposals = [q for q in edits if q["family"] == f]
        units, clips, text, digest = retime(chapters, proposals, pcm, trace["cues"], pages)
        check((len(units), units[-1]["end_frame_exclusive"], len(clips), len(text)) == spec[3:], "wrong totals")
        for c in units:
            c.update(decoded[c["unit"]])
        special = verify_slots(trace, units, clips, text) if n == 26 else []
        windows.extend(special)
        pairs = check_mix(n, units, clips, expected, special)
        tail = button_tails(n, buttons, units, clips, text, pcm)
        refs = geo.keyed([x for x in units_v370 if x["family"] == f], "unit")
        recheck_video(root, n, paths["none"], parts, chapters, tail, refs, media_clock, pins)
        tails.extend(tail)
        grid.extend(units)
        captions.extend(text)
        audio.extend(clips)
        families.append(dict(group=n, family=f, events=len(rows), units=len(units), frames=spec[4],
                             moved=sum(q["moved"] == "True" for q in proposals), cues=len(clips),
                             voice=len(text), se=len(clips)-len(text), bgm_excluded=spec[2],
                             sample_sensitive_pairs=pairs, old_pcm=sha(pcm), proposed_pcm=digest,
                             lowest_aac_cosine=min(x["aac_cosine"] for x in units if x["aac_cosine"] != ""),
                             aac_padding_samples=padding, button_units=len(tail),
                             after_button=sum(x["tail_frames"] for x in tail), approved=False))
        del pcm
    check(len(tails) == 27 and sum(x["routes"] for x in tails) == 107 and
          sum(x["tail_frames"] for x in tails) == 1743 and
          Counter(x["graph_tail"] for x in tails) == Counter(
              CLONED_BUTTON=4, NONE=3, FROZEN_PRIOR=18, CLEAR=2), "tail scope drift")
    summary = dict(status="HOLD_BACKGROUND_NOT_EMPTY_PROOF", files=len(media), chapters=len(grid),
                   cloned_button_frames=sum(x["tail_frames"] for x in tails if x["graph_tail"] == "CLONED_BUTTON"),
                   frozen_prior_frames=sum(x["tail_frames"] for x in tails if x["graph_tail"] == "FROZEN_PRIOR"),
                   clear_model_frames=sum(x["tail_frames"] for x in tails if x["graph_tail"] == "CLEAR"),
                   actual_dark_frames=sum(x["final_dark_frames"] for x in tails),
                   extra_pts_ticks=sum(x["extra_pts_ticks"] for x in tails),
                   moved=sum(x["moved"] for x in families), events=len(events), aliases=sum(x["alias"] for x in events),
                   frames=sum(x["frames"] for x in families), sound_rows=sum(q[1] for q in SCOPE.values()),
                   excluded_music=sum(x["excluded"] for x in events), retained_after_aliases=len(audio),
                   same_slot_removals=len(windows), captions_per_language=len(captions),
                   button_positions=sum(x["routes"] for x in tails), button_chapters=len(tails),
                   distinct_button_sound_and_text=len({x["signature"] for x in tails}),
                   after_button=sum(x["tail_frames"] for x in tails),
                   scope="Reordered PCM and caption coordinates; not a remux, render or native playthrough.",
                   visual_verified=False, playback_approved=False, publishable=False, review_changes=0, media_changes=0)
    return br.speech.previous.policy.outputs(summary, pins, FAMILIES=families, SOURCE_EVENTS=events, MEDIA=media,
                                             CHAPTERS=grid, CUES=audio, CAPTIONS=captions, SLOT_WINDOWS=windows,
                                             BUTTON_TAILS=tails)


def run(root, mode):
    out = audit(root)
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "report drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
