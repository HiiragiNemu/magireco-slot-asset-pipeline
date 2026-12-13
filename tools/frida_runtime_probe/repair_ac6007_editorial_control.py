"""Internal ac6007 longform comparison. Preserve complete voice, isolate the shared WIN sound."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from . import repair_ac4903_editorial_control as meeting
from .audit_final_media_history import check, sha, file_sha256

br, geo, history = meeting.audit, meeting.geo, meeting.history
ass, bg, old = br.ass, br.bg, br.old
clock, enc, speech, SPF = br.clock, meeting.enc, br.speech, br.SPF
OUT = "native416_ac6007_editorial_control_v377_20261213"
F, LANG = "ac6007", meeting.LANG
INTRO, LOSS, SOLO, PAIR, REVIVE = "ac6007_001", "ac6007_004", br.E7, br.E8, br.E10
WINS = (SOLO, PAIR, REVIVE)
V73 = "F7E60039FC54230A0634690656662021F0481F9C48AC80900742F7E4CA1F2690"
TAIL = "3F5DE4223776038B23FDEA96E9D0B68A64068ED1F6DC79EBEF657CEA77C1C376"
N = 2522
PCM = "E93EF614CDED7B5D9C4368CAE9C7088244C7FBA2908AF4B71E4F7006BB348831"
RGB = "9D6E0C0672FAB784B47B07296B9731999C896C40A0CBA62163D86F33D6AE0A75"
SUMS = "834F122B3775E269560071A679B8869DDAB4A2F05A927C984A8B22CCD1D364AD"


def load(root):
    pins = {}
    records, wins = geo.readback(root, pins, br.OUT, meeting.V374, ["INPUTS.json", "WIN.csv"])
    refs, clocks = geo.readback(root, pins, old.OUT, bg.states.V370, ["INPUTS.json", "SOURCE_CLOCKS.csv"])
    primary, index = ass.indexes(root, pins)
    fixed, _, pages, media, current, mix, original, scripts = ass.prepare(root, 24, primary, index, pins, {})
    ass.check_media(media, current, mix, original, pins)
    for name, blob in fixed.items():
        history.link(pins, root/ass.OUT/name, sha(blob))
    path = scripts["ja"].parent/"PRODUCTION_MANIFEST.json"
    plan = geo.pinned(pins, path, records[str(path)])
    src = Path(plan["authority"]["path"])
    doc = geo.pinned(pins, src, records[str(src)])
    parts = doc["event_manifests"]
    proj = ass.ref(pins, doc["inputs"]["projection_authority"])
    presentation = ass.ref(pins, proj["inputs"][0])
    chunks = geo.keyed(ass.ref(pins, proj["inputs"][1])["z2d_chunks"], "name")
    check(proj["inputs"][3]["sha256"] == geo.duo.GDP and
          presentation["exact_slot_binary"]["inherited_sha256"] == geo.duo.abi.GAME, "wrong binary")
    mapping = bg.layer_map(ass.ref(pins, proj["inputs"][3])["project"]["layers"])
    params = presentation["inputs"]
    captures = geo.pinned(pins, Path(params["runtime_scene_motion"]), params["runtime_scene_motion_sha256"])["events"]
    routes = geo.pinned(pins, root/"native_dirinfo_event_tables_v255_20260824"/"dirinfo_event_routes.csv", bg.TABLE)
    order, rows = br.routes(24, routes, captures, doc["dirinfo_routes"], plan["chapters"])
    check(order == doc["editorial_order"] and not any(row["old_reversed"] for row in rows), "route order")
    ref = geo.pinned(pins, root/br.lp.index.release.CENSUS/"SUMMARY.json", br.lp.index.hosts.CENSUS)["inputs"]["binary"]
    binary = Path(ref["path"])
    history.link(pins, binary, geo.duo.abi.GAME)
    _, hosts, census, parsed = br.game(root, pins, binary)
    nodes, layers, schedule = br.timelines(24, hosts, census, parsed, captures, chunks, mapping, parts, refs, pins)
    base, omitted = br.audio_review(root, binary, src, 24, mix, parts, pins)
    check([(x["request"], x["omitted"]) for x in omitted if x["disposition"] != "ZERO_EOS"] ==
          [(1034, 116801)], "tail drift")
    chapters = geo.keyed(plan["chapters"], "event")
    track = mix["mix"]
    measured = br.victory_pairs(schedule, chapters, base, track["cues"], pages)
    check(history.csv_bytes(measured) == history.csv_bytes(wins), "different overlaps")
    previous = geo.pinned(pins, root/"bilibili_incremental_review_v73_ac6007_event_global_20260817"/
                          "ac6007/BATCH_MANIFEST.json", V73)
    return pins, parts, rows, nodes, layers, schedule, track, pages, scripts, geo.keyed(clocks, "sha256"), previous


def audible(wave):
    check(wave.ndim == 2 and wave.shape[1] == 2 and np.isfinite(wave).all(), "bad PCM")
    nonzero = np.flatnonzero(wave.any(axis=1))
    check(len(nonzero), "unexpected empty cue")
    return int(nonzero[-1])+1


def ceil_frame(position):
    return (position+SPF-1)//SPF


def intro_report(waves, cues, previous):
    q, = [x for x in cues if x["request"] == 1034]
    check(q["start_sample"] == 0 and q["unit"] == INTRO and q["bus"] == "SE" and q["sound_id"] == 4010
          and q["samples"] == 227*SPF, "unexpected 1034")
    tail = waves[q["sha256"]][q["samples"]:]
    check(sha(tail) == TAIL and len(tail) == 116801 and tail.any(axis=1).all(), "different 1034 tail")
    report = []
    for route in previous["routes"]:
        a, b = route["timeline"][:2]
        original, = [x for x in route["route_pcm_audit"]["scene_se_overlays"] if x["request_id"] == 1034]
        check(a["event"] == INTRO and a["end_frame"] == b["start_frame"] == 203 and
              original["start_sample"] == 0 and original["source_sha256"] == q["sha256"], "v73 boundary")
        for x in cues:
            if x["unit"] == b["event"]:
                sample = x["start_sample"]
                after = waves[x["sha256"]][:max(0, len(tail)-sample)]
                overlap = tail[sample:sample+len(after)].any(axis=1) & after.any(axis=1)
                report.append(dict(next_event=b["event"], request=x["request"], bus=x["bus"],
                                   start_after_cut=sample, nonzero_overlap_if_continued=int(overlap.sum()),
                                   measured_at_device=False))
    check(len(report) == 6 and len({x["next_event"] for x in report}) == 2, "missing entry comparison")
    return report


def tail_map(schedule, cues, waves):
    """Use the longest WIN-only suffix once; never hard-cut a victory sound at a picture join."""
    win = {e: [x for x in cues if x["unit"] == e and x["request"] == 946] for e in WINS}
    check(all(len(v) == 1 for v in win.values()), "missing or repeated victory sound")
    sounds = [v[0] for v in win.values()]
    check(len({x["sha256"] for x in sounds}) == 1 and
          all(x["bus"] == "SE" and x["sound_id"] == 3450 and x["samples"] == 423973 for x in sounds),
          "not one shared recording")
    winner = win[PAIR][0]
    wave = waves[winner["sha256"]]
    check(audible(wave) == 404544 and wave[:404544].any(axis=1).all(), "not a continuous WIN")
    master = schedule[PAIR][0]
    aliases = {}
    for e in (SOLO, REVIVE):
        other = schedule[e][0]
        length = br.suffix(other, master)
        first, into = len(other)-length, len(master)-length
        phase = first*SPF-win[e][0]["start_sample"]
        check(length > 0 and (first, into) == ((260, 285) if e == SOLO else (335, 325))
              and other[first:] == master[into:] and all(len(x) == 1 for x in other[first:])
              and phase == into*SPF-winner["start_sample"] and 0 < phase < audible(wave)
              and wave[phase-1].any() and wave[phase].any(), "no sample-aligned WIN-only alias")
        aliases[e] = dict(event=e, source_first=first, canonical=PAIR, canonical_first=into, frames=length,
                          common_request=946, phase_samples=phase, hard_cut_left_peak=float(abs(wave[phase-1]).max()),
                          hard_cut_right_peak=float(abs(wave[phase]).max()))
    return aliases


def limits(event, schedule, aliases, cues, waves, pages):
    native, legacy = schedule[event]
    bound = aliases[event]["source_first"] if event in aliases else max(len(native), len(legacy))
    for q in cues:
        if q["unit"] != event or (event in aliases and q["request"] == 946):
            continue
        count = audible(waves[q["sha256"]])
        if q["bus"] == "VOICE":
            count = len(waves[q["sha256"]])
        bound = max(bound, ceil_frame(q["start_sample"]+count))
    for p in pages:
        if p["event"] == event:
            bound = max(bound, p["new_end"]-p["base"])
    if event in aliases:
        check(bound == aliases[event]["source_first"], "voice, subtitle or distinct SE crosses alias")
    return bound


def picture_schedule(event, schedule, nodes, layers, limit, aliases):
    native, first = schedule[event]
    if event in aliases:
        check(limit == aliases[event]["source_first"] and limit < len(native), "unsafe cut")
        return native[:limit]
    check(limit >= max(len(native), len(first)), "source loss")
    if limit == len(native):
        return native
    if event == LOSS:
        check(len(native[-1]) == 1 and native[-1] == native[-2], "unexpected hold")
        return native + native[-1:]*(limit-len(native))
    check(event not in WINS, "no victory extension")
    # Only for an editorial audio overhang. Clock keys repeat within the clip, not proof of parent lifetime.
    active = [x for x in nodes if x["event"] == event]
    check(len(active) == (2 if event == INTRO else 1), "ambiguous extension")
    out = [[] for _ in range(limit)]
    for h in active:
        check(h["flags"] == [0, 3, 1] and h["offset"] == 0 and h["end_exclusive"] == len(native), "host lifetime")
        cells = [x for x in layers if x["event"] == event and x["host"] == h["host"] and x["sha256"]]
        start, end = min(x["start"] for x in cells), h["first_pass_end"]
        check(max(x["end"] for x in cells) == end, "host range")
        ticks = br.movie_clock([start, end-1]*3+[-1], h["flags"], end-start, h["scene_loop"], limit)
        for j, key in enumerate(ticks):
            if key is not None:
                cell, = [x for x in cells if x["start"] <= start+key < x["end"]]
                out[j].append((cell["sha256"], start+key-cell["start"]))
    frames = list(map(tuple, out))
    check(frames[:len(native)] == native and all(frames), "clock does not reproduce branch")
    return frames


def edit(track, schedule, nodes, layers, pages, previous, pins):
    waves, cues = {}, track["cues"]
    for q in cues:
        digest, path = q["sha256"], Path(q["source"])
        history.link(pins, path, digest)
        if digest not in waves:
            waves[digest] = clock.audio(path)
    report = intro_report(waves, cues, previous)
    aliases = tail_map(schedule, cues, waves)
    cuts, audio, text, sequences = [], [], [], {}
    cursor = 0
    for part in track["chapters"]:
        event = part["event"]
        size = limits(event, schedule, aliases, cues, waves, pages)
        sequences[event] = picture_schedule(event, schedule, nodes, layers, size, aliases)
        check(len(sequences[event]) == size, "incorrect span")
        cuts.append(dict(event=event, old_start=part["start_frame"], old_end=part["end_frame_exclusive"],
                         start_frame=cursor, end_frame_exclusive=cursor+size, frames=size,
                         parent_frames=len(schedule[event][0]), editorial_extension=max(0, size-len(schedule[event][0]))))
        cursor += size
    clock.grid(cuts, N)
    by_event = geo.keyed(cuts, "event")
    pcm = np.zeros((cursor*SPF, 2), dtype="<f4")
    for q in cues:
        e = q["unit"]
        wave = waves[q["sha256"]]
        row = by_event[e]
        common = e in aliases and q["request"] == 946
        anchor = by_event[PAIR]["start_frame"]*SPF+180*SPF if common else row["start_frame"]*SPF+q["start_sample"]
        take = min(len(wave), (by_event[PAIR] if common else row)["end_frame_exclusive"]*SPF-anchor)
        check(q["destination_sample"] == row["old_start"]*SPF+q["start_sample"]
              and take > 0 and not wave[take:].any() and (take == len(wave) or q["bus"] == "SE"),
              "truncated signal")
        if not common:
            pcm[anchor:anchor+take] += wave[:take]
        audio.append(dict(event=e, request=q["request"], bus=q["bus"], sha256=q["sha256"],
                          start=anchor, end=anchor+take, nonzero_end=anchor+audible(wave), original=q["samples"],
                          omitted_zero_samples=len(wave)-take, alias_of=PAIR if common else ""))
    pcm *= track["gain"]
    check(np.isfinite(pcm).all() and float(abs(pcm).max()) < .801, "mix peak")
    victory, = [x for x in audio if x["request"] == 946 and not x["alias_of"]]
    for e, ref in aliases.items():
        same, = [x for x in audio if x["event"] == e and x["alias_of"]]
        check(all(victory[k] == same[k] for k in ("start", "end", "sha256")), "wrong WIN target")
        ref["target_start"] = by_event[PAIR]["start_frame"]+ref["canonical_first"]
        check(victory["start"]+ref["phase_samples"] == ref["target_start"]*SPF, "WIN phase")
    for p in pages:
        cut = by_event[p["event"]]
        delta = cut["start_frame"]-cut["old_start"]
        first, last = p["new_start"]+delta, p["new_end"]+delta
        voice, = [q for q in audio if q["event"] == p["event"] and q["request"] == p["request"]]
        check(voice["bus"] == "VOICE" and not voice["alias_of"] and voice["sha256"] == p["recording"]
              and voice["start"] == p["start_sample"]+delta*SPF and voice["end"]-voice["start"] == p["samples"]
              and cut["start_frame"] <= first < last <= cut["end_frame_exclusive"], "voice/page drift")
        text.append(dict(event=p["event"], request=p["request"], old_page=p["page"], page=p["page"],
                         new_start=first, new_end=last, start_cs=speech.cs_for_frame(first),
                         end_cs=speech.cs_for_frame(last), ja=p["ja"], zh=p["zh"]))
    check(len(audio) == 39 and len(pages) == sum(x["bus"] == "VOICE" for x in audio) == 20
          and len({x["sha256"] for x in audio if not x["alias_of"]}) == len(waves), "lost source")
    return cuts, audio, text, sequences, pcm, list(aliases.values()), report


def planes(src, clocks, pins, rect):
    rgb, alpha = bg.unpack(src, clocks, pins)
    size = src["width"], src["height"]
    if rect == [0, 0, 416, 232]:
        if size == (416, 232):
            return rgb, alpha
        check(size == (208, 120) and src["official_name"] == "ac8040_kyo_anten", "unexpected overlay")
        return geo.duo.canvas(rgb), geo.duo.canvas(alpha)
    check(rect == [63, 0, 290, 232] and size in ((512, 416), (320, 256)), "unexpected content rectangle")
    # Components are projected inside the original 416 canvas, never enlarge a delivery canvas.
    def convert(seq):
        return np.stack([np.asarray(Image.fromarray(frame).resize((290, 232), Image.Resampling.BILINEAR))
                         for frame in seq])
    return convert(rgb), convert(alpha)


def pictures(parts, clocks, pins, seq, cuts):
    film = np.zeros((N, 232, 416, 3), dtype="u1")
    timeline, seen, all_frames, refs = [], set(), set(), {}
    ends = {item["source"]["sha256"]: e for e in seq for item in old.layers(parts[e])}
    for cut in cuts:
        event = cut["event"]
        part = parts[event]
        projection = part["projection"]
        rect = projection["output_content_rect_xywh"]
        check(projection["output_canvas"] == [416, 232], "wrong output size")
        for layer in old.layers(part):
            src = layer["source"]
            digest = src["sha256"]
            check([layer["output_"+k] for k in ("x", "y", "width", "height")] == rect
                  and layer["effective_renderer_state"] == 1, "unbound placement")
            if digest not in refs:
                refs[digest] = (*planes(src, clocks, pins, rect), rect)
                all_frames.update((digest, t) for t in range(src["frame_count"]))
        x, y, width, height = rect
        for j, frame in enumerate(seq[event]):
            k = cut["start_frame"]+j
            image = film[k, y:y+height, x:x+width]
            check(frame, "empty visual")
            for digest, pos in frame:
                rgb, alpha, dst = refs[digest]
                check(0 <= pos < len(rgb) and dst == rect, "missing plane")
                image[:] = geo.duo.source_over(image, rgb[pos], alpha[pos])
                seen.add((digest, pos))
            timeline.append(dict(frame=k, event=event, local=j, layers="|".join(f"{d}:{v}" for d, v in frame),
                                 after_parent=j >= cut["parent_frames"], rgb=sha(film[k])))
        refs = {key: item for key, item in refs.items() if ends[key] != event}
    check(not refs and len(ends) == 33 and len(seen) == 2120 and seen == all_frames and len(timeline) == N,
          "source ordinals missing")
    return film, timeline


def build(root):
    (pins, parts, rows, nodes, layers, schedule, track, pages, scripts, clocks, previous) = load(root)
    cuts, audio, text, seq, pcm, aliases, report = edit(track, schedule, nodes, layers, pages, previous, pins)
    film, timeline = pictures(parts, clocks, pins, seq, cuts)
    for item in aliases:
        a = next(x["start_frame"] for x in cuts if x["event"] == item["event"])
        t = item["target_start"]
        check(timeline[t]["event"] == PAIR and a != t and
              all(tuple(f"{d}:{v}" for d, v in f) == tuple(timeline[t+i]["layers"].split("|"))
                  for i, f in enumerate(schedule[item["event"]][0][item["source_first"]:])), "uncovered WIN frames")
    intro, = [x for x in audio if x["request"] == 1034]
    check(intro["end"] == 480001 and intro["start"] == 0 and cuts[0]["frames"] == 301
          and not pcm[intro["end"]:301*SPF].any(), "intro overhang")
    absent = [item for item in layers if not item["sha256"]]
    check(len(nodes) == 26 and len(layers) == 62 and len(absent) == 12 and len(rows) == 5, "source set")
    summary = dict(status="INTERNAL_EDITORIAL_CONTROL_ONLY", family=F, groups=1, versions=3, routes=len(rows),
                   events=len(seq), frames=N, old_frames=3016, source_files=33, source_ordinals=2120,
                   editorial_extension=sum(x["editorial_extension"] for x in cuts), voice=20, se_occurrences=19,
                   se_mixed=17, bgm_excluded=3, shared_946_plays=1, represented_WIN_frames=270,
                   restored_1034_samples=116801, intro_padding=1599, restored_tail_sha256=TAIL,
                   pages=len(text), overlaps=sum(a["page"] < b["page"] and max(a["new_start"], b["new_start"])
                       < min(a["new_end"], b["new_end"]) for a in text for b in text),
                   rgb_sha256=sha(film), pcm_sha256=sha(pcm), gain=track["gain"],
                   unlisted_add_names=sorted({x["source"] for x in absent}),
                   signal_edit="common 946 only in the paired win; earlier starts in other wins intentionally absent",
                   unresolved=["1034 stop vs continuation", "946 shared-bed edit", "device planes and cut durations",
                               "003 first-pass art beyond parent", "unlisted add names", "owner playback"],
                   approved=False, publishable=False, native_session=False, review_changed=False)
    check(summary["overlaps"] == 7 and summary["pcm_sha256"] == PCM and summary["rgb_sha256"] == RGB
          and summary["represented_WIN_frames"] == sum(x["frames"] for x in aliases),
          "caption overlaps or reconstruction drift")
    tables = dict(CUTS=cuts, AUDIO=audio, SUBTITLES=text, TIMELINE=timeline, ROUTES=rows,
                  WIN_ALIASES=aliases, INTRO_IF_CONTINUED=report)
    files = {v.name: meeting.rewrite(v, text) for v in scripts.values()}
    return summary, pins, tables, files, film, pcm


def path_at(folder, lang):
    return folder/f"INTERNAL_ONLY_ac6007_editorial__{lang}.mp4"


def overlapping_pages(none, output, script, pages):
    # Include both sides of each appearance/disappearance, also when another line stays visible.
    edges = sorted({0, N} | {x[k] for x in pages for k in ("new_start", "new_end")})
    points = sorted({n+d for n in edges for d in (-1, 0, 1) if 0 <= n+d < N} |
                    {(a+b)//2 for a, b in zip(edges, edges[1:])})
    clean = ass.sample(none, points)
    goal = ass.sample(none, points, script, stable=True)
    actual = ass.sample(output, points)
    result = []
    for frame, raw, expected, observed in zip(points, clean, goal, actual, strict=True):
        active = ass.active(pages, "new", frame)
        mask = abs(expected.astype("i2")-raw) > 48
        error = abs(expected.astype("i2")-observed)
        mae = float(error[mask].mean()) if mask.any() else 0.
        check((mask.sum() > 80) == bool(active) and mae < 10 and (error > 70).sum() < 60,
              f"caption mismatch: {frame} {active} {mae}")
        result.append(dict(frame=frame, active=list(active), glyph_mae=round(mae, 6)))
    check({k for x in result for k in x["active"]} == set(range(1, 21)) and
          any(len(x["active"]) > 1 for x in result), "lost caption span")
    return result


def playback(folder, data, create):
    summary, pins, tables, files, film, pcm = data
    if create:
        history.save(folder, files)
    check(all((folder/k).read_bytes() == v for k, v in files.items()), "changed subtitles")
    filters = {k: ass.STABLE.format(name=f"{F}_exhaustive_{k}.ass") for k in LANG[1:]}
    if create:
        enc.encode(folder, film, pcm, filters, path_for=path_at)
    none = path_at(folder, "none")
    ref = enc.grid.pix.bottom(none, N)
    pages = tables["SUBTITLES"]
    slots = [dict(start_ms=x["start_cs"]*10, end_ms=x["end_cs"]*10) for x in pages]
    checks, hashes = {}, {}
    for lang in LANG:
        path = path_at(folder, lang)
        record = enc.probe(path, N)
        wave = clock.audio(path)
        record["peak"] = round(float(abs(wave).max()), 8)
        record["min_chapter_cosine"] = round(clock.similarity(pcm, wave, tables["CUTS"]), 8)
        check(record["peak"] < 1, "clipped AAC")
        if lang == "none":
            y = np.frombuffer(geo.ao.media.decode(path), "u1").reshape(N, 232, 416)
            record["max_luma_mae"] = meeting.control.luma_error(film, y)
            record["dark_spans"] = speech.dark_spans(y)
            check(not record["dark_spans"], "empty control picture")
            record["intro_tail_cosine"] = round(clock.similarity(pcm, wave, [
                dict(start_frame=227, end_frame_exclusive=301)]), 8)
        else:
            script = folder/f"{F}_exhaustive_{lang}.ass"
            record["glyphs"] = enc.grid.burn_check(none, ref, path, filters[lang], slots, F, lang)
            record["seams"] = overlapping_pages(none, path, script, pages)
        checks[lang] = record
        hashes[path.name] = record["sha256"]
    check(len(set(hashes.values())) == 3 and len({v["aac"] for v in checks.values()}) == 1,
          "edition mismatch")
    out = speech.previous.policy.outputs(summary, pins, **tables)
    out.update(files)
    out["PLAYBACK.json"] = history.json_bytes(checks)
    hashes.update({k: sha(v) for k, v in out.items() if k != "SHA256SUMS.txt"})
    out["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items())).encode()
    if create:
        history.save(folder, out)
    check(all((folder/k).read_bytes() == v for k, v in out.items()) and
          {p.name for p in folder.iterdir()} == set(hashes) | {"SHA256SUMS.txt"}, "unexpected contents")
    return sha(out["SHA256SUMS.txt"])


def run(root, mode):
    folder = root/OUT
    check(mode in ("preflight", "save", "verify") and (mode != "save" or not folder.exists()), "mode or path")
    if mode == "verify":
        check(folder.resolve(strict=True).parent == root and file_sha256(folder/"SHA256SUMS.txt") == SUMS,
              "changed evidence")
    data = build(root)
    print(history.json_bytes(data[0]).decode(), flush=True)
    if mode == "save":
        with TemporaryDirectory(dir=root, prefix="ac6007_control_") as tmp:
            stage = Path(tmp)/OUT
            stage.mkdir()
            digest = playback(stage, data, True)
            check(digest == SUMS and not folder.exists(), "unexpected revision")
            stage.rename(folder)
            print(folder, digest)
    elif mode == "verify":
        digest = playback(folder, data, False)
        check(digest == SUMS, "control changed")
        print(folder, digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
