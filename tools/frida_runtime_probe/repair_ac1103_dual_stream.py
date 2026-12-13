"""Offline, internal ac1103 no-BGM comparison, not a dispatch or release plan.

One chapter per distinct event, not one movie per DirInfo row. Preserve the
verified cue grid within each event; only advance later chapters as units.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_layer_geometry as geo
from . import build_ac1103_exhaustive_authoritative_longform as original
from . import repair_native416_presentation_grid as grid
from . import report_final_media_history as history
from .audit_final_media_history import check, file_sha256, sha
from .audit_native416_shared_endings import pinned

duo, ao = geo.duo, geo.ao
cap, fx = duo.cap, ao.fx
OUT = "native416_ac1103_dual_stream_comparison_v352_20261213"
GEOMETRY = "5891EC1B46EF67E96479CEA096071603A474CDAB8BCB76AC0CBBD89CF5F48EB6"
TAILS = "C32CD86A06629D852194C9422A212F649FF644CBA957DE728AB82DDDFF2E8401"
ROUTES = "A06428743273A3D8E6B8ED9DAAB075DE657EE06B0F159894532B4C6C6917547E"
F = "ac1103"
LANG = ("none", "ja", "zh")
SPF = 1600
LENGTHS = [210, 202, 210, 202, 120, 288, 213, 155, 212, 113, 359, 260, 527]


def routes(table, mapping, order):
    check(tuple(order) == original.EDITORIAL_ORDER and set(order) == original.REQUIRED_EVENTS
          and len(set(order)) == len(order) == 13, "editorial scope")
    paths = defaultdict(dict)
    for x in table:
        if x["family"] != F:
            continue
        for pair in x["routes"].split("|"):
            row, slot = map(int, pair.split(":"))
            check(slot not in paths[row], "ambiguous route selector")
            paths[row][slot] = x["event"]
    actual = {str(i): [p[k] for k in sorted(p)] for i, p in paths.items()}
    check(actual == mapping and set(paths) == set(range(31))
          and len(set(map(tuple, actual.values()))) == 31
          and {e for path in actual.values() for e in path} == set(order), "incomplete routes")
    rows = []
    for i in range(31):
        path = actual[str(i)]
        indices = [order.index(e)+1 for e in path]
        check(indices == sorted(set(indices)), "backwards or duplicate chapter")
        rows.append(dict(row=i, events="|".join(path), chapters="|".join(map(str, indices))))
    return rows


def validate_scope(root, pins, doc, rows, missing, mix, pages):
    endpoints, ledger = geo.readback(root, pins, geo.tails.OUT, TAILS, ["ENDPOINTS.csv", "AUDIO.csv"])
    tails = {x["event"]: int(x["legacy_tail"]) for x in endpoints if x["event"].startswith(F+"_")}
    check(tails == {"ac1103_006": 29, "ac1103_013": 13}, "tail audit mismatch")
    music = [x for x in ledger if x["event"] in tails and x["volume_bus"] == "BGM"]
    check(sorted((x["event"], x["request_id"], x["sound_id"], x["start_ms"]) for x in music) ==
          [("ac1103_006", "229", "554", "8254"), ("ac1103_013", "229", "554", "13333")],
          "music ledger mismatch")
    effects = [x for x in pinned(pins, root/ao.OUT/"EFFECTS.csv", duo.EFFECTS) if x["event"].startswith(F+"_")]
    check([(x["event"], x["request"]) for x in effects] == [("ac1103_003", "947"), ("ac1103_005", "1040")]
          and all(x["auto_add"] == "False" for x in effects), "secondary scope changed")
    ref, = doc["runtime_event_manifest_sources"]
    runtime = pinned(pins, Path(ref["path"]), fx.RUNTIME)
    event = "ac1103_013"
    # The original observations are Z2D string writes, not successful opens.
    # Count missing add names here without inventing substitute footage.
    written = [x["official_name"] for x in runtime["video_assets"]]
    check(len(written) == 14 and Counter(written) ==
          Counter(x["name"] for x in rows+missing if x["event"] == event), "revival layer mismatch")
    sounds = [(x["request_id"], x["relative_ms"]) for x in runtime["sound_assets"]]
    keep = [(c["request"], c["start_sample"]//48) for c in mix["cues"] if c["unit"] == event]
    check(len(sounds) == 8 and sounds == keep+[("229", 13333)], "revival request mismatch")
    validate_audio(mix["cues"], pages)
    return {"EXCLUDED_MUSIC.csv": history.csv_bytes(music), "SECONDARY_HELD.csv": history.csv_bytes(effects)}


def validate_audio(cues, pages):
    check(Counter(c["basis"] for c in cues) == Counter(parent_frame=29, runtime_ms=7, event_ms=21)
          and Counter(c["bus"] for c in cues) == Counter(SE=23, VOICE=34)
          and all(c["request"] not in {"229", "947", "1040"} and int(c["sound_id"]) != 554 for c in cues),
          "cue or bus mismatch")
    check(len(pages) == 33 and Counter((p["event"], k) for p in pages for k in p["requests"].split("|"))
          == Counter((c["unit"], c["request"]) for c in cues if c["bus"] == "VOICE"), "unpaired dialogue")


def audio_cut(c):
    if (c["unit"], c["request"]) != ("ac1103_012", "1085"):
        return c["samples"], c["policy"]
    wave, _ = fx.source_wave(Path(c["source"]), c["granule"])
    n, why = fx.bounded_length(c["unit"], c["request"], c["bus"], 260*SPF, wave)
    check(n+1 == c["samples"] == len(wave) and why == "zero_eos_outside_editorial_boundary",
          "expected one silent EOS sample")
    return n, why


def rebase(mix, pages, rows, pcm):
    cursor, chapters, edits, chunks = 0, [], [], []
    for old in mix["chapters"]:
        e, a, b = old["event"], old["start_frame"], old["end_frame_exclusive"]
        part = [dict(c) for c in mix["cues"] if c["unit"] == e]
        for c in part:
            check(c["destination_sample"] == a*SPF+c["start_sample"], "source clock mismatch")
            c["samples"], c["policy"] = audio_cut(c)
            c["destination_sample"] = cursor*SPF+c["start_sample"]
        picture = max(int(x["host_first"])+int(x["local_end"]) for x in rows if x["event"] == e)
        subtitle = max(p["end"]-a for p in pages if p["event"] == e)
        samples = max(c["start_sample"]+c["samples"] for c in part)
        n = max(picture, subtitle, (samples+SPF-1)//SPF)
        check(0 < n <= b-a and not pcm[(a+n)*SPF:b*SPF].any(), "active or unproven tail")
        clip = pcm[a*SPF:(a+n)*SPF]
        chapters.append(dict(event=e, start_frame=cursor, end_frame_exclusive=cursor+n, frames=n,
                             old_first=a, removed=b-a-n, first_pass=picture, last_caption=subtitle,
                             audio_samples=samples, pcm_sha256=sha(clip)))
        chunks.append(clip)
        cursor += n
        edits.extend(part)
    check([c["frames"] for c in chapters] == LENGTHS and len(edits) == 57 and len(pcm) == 3114*SPF
          and {c["event"]: c["removed"] for c in chapters if c["removed"]} ==
          {"ac1103_006": 29, "ac1103_012": 1, "ac1103_013": 13}, "wrong rebase")
    return chapters, edits, np.concatenate(chunks)


def indices(row, n):
    a, b = int(row["local_first"]), int(row["local_end"])
    check(b-a == int(row["frames"]) > 0, "trimmed movie")
    hits = []
    for i in range(n):
        frame = geo.parent.loops.scene_frame_at(
            event_frame=i, key_start_frame=int(row["host_first"]), scene_start_frame=0,
            scene_end_frame_inclusive=int(row["host_frames"])-1,
            scene_loop_frame=int(row["loop"]), motion_mode=int(row["mode"]))
        if frame is not None and a <= frame < b:
            hits.append((i, frame-a))
    check({k for _, k in hits} == set(range(b-a)), "incomplete source pass")
    return np.asarray(hits, dtype=np.int32).T


def draw(out, chapter, layers, fetch, masks):
    occupied = np.zeros(len(out), dtype=bool)
    records = []
    for x in sorted(layers, key=lambda v: (int(v["slot"]), int(v["child_order"]), -int(v["tag"]))):
        frames, samples = indices(x, len(out))
        rgb, alpha = fetch(x)
        front = x["screen"] == "True"
        if front:
            check(occupied[frames].all() and alpha.min() == 0, "overlay without base or transparency")
            if x["width"] == "416":
                length = len(rgb)
                check(np.all(np.diff(frames[:length]) == 1) and np.array_equal(samples[:length], np.arange(length)),
                      "broken comparison window")
                masks.append((x["event"], x["name"], int(frames[0]), ao.picture_mask(rgb, alpha)))
            for j in range(0, len(frames), 30):
                dest, src = frames[j:j+30], samples[j:j+30]
                out[dest] = duo.source_over(out[dest], rgb[src], alpha[src])
        else:
            check(not occupied[frames].any() and alpha.min() == 255, "intersecting or translucent base")
            out[frames] = rgb[samples]
            occupied[frames] = True
        records.append(dict(**x, destinations=len(frames), replayed=len(frames)-len(rgb),
                            frame_map_sha256=sha(np.column_stack((frames, samples)).astype("<i4"))))
    check(occupied.all(), "missing base frames")
    chapter["rgb_sha256"] = sha(out)
    return records


def compose(root, pins, rows, sources, chapters):
    catalog = geo.keyed(pinned(pins, root/"native416_static_source_universe_v219r5_20260824"/
                               "ALL_COMPILED_CRI_MEDIA_PROBES.csv", geo.sc.CATALOG), "official_name")
    packages, bound = geo.pictures(root, pins)
    left = Counter(x["identity"] for x in rows)
    cache, masks, records = {}, [], []

    def fetch(x):
        identity = x["identity"]
        if identity not in cache:
            meta, rgb, alpha = ao.decode_picture(catalog[x["name"]], packages, bound)
            check(meta["identity"] == identity and meta["source"] == x["name"]
                  and all(str(meta[k]) == sources[identity][k] for k in
                          ("raw_sha256", "raw_y_sha256", "width", "height", "frames")), "source drift")
            cache[identity] = duo.canvas(rgb), duo.canvas(alpha)
        result = cache[identity]
        left[identity] -= 1
        if left[identity] == 0:
            del cache[identity]
        return result

    film = np.empty((sum(LENGTHS), 232, 416, 3), "u1")
    for c in chapters:
        out = film[c["start_frame"]:c["end_frame_exclusive"]]
        records.extend(draw(out, c, [x for x in rows if x["event"] == c["event"]], fetch, masks))
    check(not cache and not any(left.values()) and len(records) == 53 and len(masks) == 8
          and len({(c["rgb_sha256"], c["pcm_sha256"]) for c in chapters}) == 13, "coverage or AV duplicate")
    return film, masks, records


def replay(root):
    pins = {}
    geo.native(root, pins)
    docs, master, _ = geo.prior_edits(root, pins)
    group, report, mix = master[F]
    pages = report["captions"]["page_windows"]
    authority = pinned(pins, root/"ac1103_event_global_route_inputs_v1_20260818"/
                       "AC1103_EVENT_GLOBAL_ROUTE_AUTHORITY.json", ROUTES)
    events, = ao.sec.tables(root, pins, "EVENTS.csv")
    paths = routes(events, authority["dirinfo"]["source_resolved_routes"], [x["event"] for x in mix["chapters"]])
    layers, sources, absent = geo.readback(root, pins, geo.OUT, GEOMETRY,
                                           ["PLACEMENTS.csv", "SOURCES.csv", "ABSENT.csv"])
    rows, missing = [[x for x in collection if x["event"] in original.REQUIRED_EVENTS] for collection in (layers, absent)]
    check(len(rows) == 53 and len({x["identity"] for x in rows}) == 35 and len(missing) == 10
          and sum(x["screen"] == "True" for x in rows) == 14, "wrong picture scope")
    proof = validate_scope(root, pins, docs["ac1103_013"], rows, missing, mix, pages)
    pcm, trace = fx.remix(root, fx.base()[F])
    check(sha(history.json_bytes(trace)) == fx.TRACES[F] and trace == mix and sha(pcm) == mix["pcm_sha256"],
          "sound replay changed")
    chapters, cues, rebased = rebase(mix, pages, rows, pcm)
    film, masks, records = compose(root, pins, rows, geo.keyed(sources, "identity"), chapters)
    proof.update({"ROUTES.csv": history.csv_bytes(paths), "UNBOUND.csv": history.csv_bytes(missing),
                  "SCHEDULE.csv": history.csv_bytes(records), "CHAPTERS.csv": history.csv_bytes(chapters),
                  "CUES.json": history.json_bytes(cues)})
    return film, masks, rebased, chapters, proof, group, report, mix, pins


RGB_SHA = "2A8111876F4E5420CEF64F695F6791E7434904C872EC100FD411C8815C61CBD5"
PCM_SHA = "AF609E9C2B4A4605B45DF50027002938ADDB14B216C92E3D3431F404EB6D11E0"


def project(pages, text, chapters):
    by_event = geo.keyed(chapters, "event")
    cues = []
    for i, (p, sub) in enumerate(zip(pages, text, strict=True), 1):
        c = by_event[p["event"]]
        check(p["page"] == i and 0 <= p["start"]-c["old_first"] < p["end"]-c["old_first"] <= c["frames"],
              "page outside event")
        delta = c["start_frame"]-c["old_first"]
        cue = dict(sub)
        for k in ("start", "end"):
            ms = sub[k+"_ms"]
            check(duo.first_visible(ms) == p[k], "old subtitle drift")
            # Preserve the intra-frame phase where possible, never cross a frame.
            moved = (ms*30+delta*1000)//30
            if duo.first_visible(moved) != p[k]+delta:
                moved += 1
            check(duo.first_visible(moved) == p[k]+delta, "rebased page drift")
            cue[k+"_ms"] = moved
        cues.append(cue)
    return cues


def subtitles(group, report, mix, chapters, pins, *, family=F):
    sources = mix["sources"]
    manifest, = [Path(p) for p in sources if p.endswith("family_editions_manifest.json")]
    items = pinned(pins, manifest, sources[str(manifest)])["source_snapshots"]
    font, = [x for x in items if x["label"] == "audited subtitle font"]
    layout, = [x for x in items if "layout 416x232" in x["label"]]
    history.link(pins, Path(font["path"]), font["sha256"])
    style = pinned(pins, cap.TOOL/"subtitle_layout_profiles"/Path(layout["path"]).name, layout["sha256"])
    font_dir = Path(font["path"]).parent.as_posix().replace(":", "\\:")
    captions, filters = {}, {}
    for lang in LANG[1:]:
        name = f"{family}__{lang}.srt"
        path = Path(group["evidence"]["path"]).parent/name
        history.link(pins, path, report["captions"]["sidecars"][name])
        captions[lang] = project(report["captions"]["page_windows"], cap.parse_srt(path), chapters)
        vf = cap.subtitle_filter(style, srt_path=name, fonts_dir=font_dir)
        filters[lang] = "settb=1/30000,setpts=N*1000+1,"+vf+",settb=1/30,setpts=N"
    return captions, filters


def repeated_runs(keys, chapters, threshold):
    """Longest identical continuous interval per chapter pair (never dedup by picture alone)."""
    matches = []
    for i, left in enumerate(chapters):
        for right in chapters[i+1:]:
            a, b = left["start_frame"], right["start_frame"]
            best = (0, 0, 0)
            table = [0]*(right["frames"]+1)
            for j in range(left["frames"]):
                for k in range(right["frames"]-1, -1, -1):
                    n = table[k]+1 if keys[a+j] == keys[b+k] else 0
                    table[k+1] = n
                    if n > best[0]:
                        best = n, j+1-n, k+1-n
            if best[0] >= threshold:
                matches.append(dict(left=left["event"], right=right["event"], frames=best[0],
                                    left_offset=best[1], right_offset=best[2]))
    return matches


def repeats(film, pcm, chapters, captions):
    visual = [sha(x) for x in film]
    av = [(k, sha(pcm[i*SPF:(i+1)*SPF])) for i, k in enumerate(visual)]
    pages = [[] for _ in film]
    for lang, cues in captions.items():
        for c in cues:
            for frame in range(duo.first_visible(c["start_ms"]), duo.first_visible(c["end_ms"])):
                pages[frame].append((lang, c["text"]))
    return dict(picture=repeated_runs(visual, chapters, 1), picture_pcm=repeated_runs(av, chapters, 1),
                picture_pcm_text=repeated_runs(list(zip(av, pages)), chapters, 1))


def path_at(folder, lang):
    return folder/f"{F}_v352_comparison__{lang}.mp4"


def encode(folder, film, pcm, filters, *, path_for=path_at):
    common = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n"]
    none = path_for(folder, "none")
    with TemporaryDirectory(dir=folder.parent) as tmp:
        audio = Path(tmp)/"mix.m4a"
        subprocess.run(common+["-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "pipe:0",
                              "-af", "asettb=1/48000,asetpts=N", "-c:a", "aac", "-b:a", "192k",
                              "-movie_timescale", "48000", audio], input=memoryview(pcm).cast("B"), check=True)
        subprocess.run(common+["-f", "rawvideo", "-pix_fmt", "rgb24", "-s:v", "416x232", "-r", "30",
                              "-i", "pipe:0", "-i", audio, "-map", "0:v:0", "-map", "1:a:0",
                              "-map_metadata", "-1", "-map_chapters", "-1", "-fps_mode", "passthrough",
                              "-c:v", "libx264", "-preset", "slow", "-crf", "14", "-pix_fmt", "yuv420p",
                              "-c:a", "copy", "-movie_timescale", "48000", "-video_track_timescale", "15360",
                              "-movflags", "+faststart", none], input=memoryview(film).cast("B"), check=True)
    for lang, vf in filters.items():
        grid.encode(none, vf, path_for(folder, lang))


def controls(old, none, film, masks, chapters, *, prior_frames=3114, prior_bright_min=30000):
    prev = np.frombuffer(ao.media.decode(old), "u1").reshape(prior_frames, 232, 416)
    curr = np.frombuffer(ao.media.decode(none), "u1").reshape(len(film), 232, 416)
    by_event = geo.keyed(chapters, "event")
    audits = []
    for e, name, start, mask in masks:
        c = by_event[e]
        a, b = c["old_first"]+start, c["start_frame"]+start
        before = ao.compare_dark_pixels(prev[a:a+len(mask)], mask)
        after = ao.compare_dark_pixels(curr[b:b+len(mask)], mask)
        check(before["bright_samples"] > prior_bright_min and after["bright_samples"] == 0,
              f"dark detail {e} {name}: {before} -> {after}")
        audits.append(dict(event=e, layer=name, old_first=a, new_first=b, before=before, after=after))
    errors = []
    for j in range(0, len(film), 30):
        src = film[j:j+30].astype(np.float32)
        target = src[..., 0]*.299 + src[..., 1]*.587 + src[..., 2]*.114
        errors.extend(abs(target-curr[j:j+30]).mean((1, 2)).tolist())
    check(len(errors) == len(film) and max(errors) < 6, f"luma mismatch {max(errors)}")
    return dict(comparisons=audits, before=sum(x["before"]["bright_samples"] for x in audits),
                after=sum(x["after"]["bright_samples"] for x in audits), max_mae=round(max(errors), 6))


def probe(path, n):
    media = cap.probe_media(path)
    clock = cap.packets(path, n)
    track, jumps = grid.pts.probe(path, n)
    check(media["frame_count"] == n and media["width"] == 416 and media["height"] == 232
          and media["video_codec"] == "h264" and media["audio_codec"] == "aac"
          and media["audio_sample_rate"] == 48000 and media["audio_channels"] == 2
          and cap.clean(clock) and clock["end_error_samples"] == 0
          and not jumps and track["exact"] and track["average_rate"] == media["frame_rate"] == "30/1",
          f"clock or format {path}: {clock} {track}")
    return dict(media=media, audio=clock, pts=track, aac=cap.stream_sha(path, "a:0"), sha256=file_sha256(path))


def verify(folder, group, film, pcm, masks, chapters, captions, filters):
    none = path_at(folder, "none")
    files = {lang: probe(path_at(folder, lang), len(film)) for lang in LANG}
    check(len({u["aac"] for u in files.values()}) == 1 and len({u["sha256"] for u in files.values()}) == 3,
          "edition mismatch")
    old, = [Path(x["path"]) for x in group["media"] if x["edition"] == "none"]
    alpha = controls(old, none, film, masks, chapters)
    decoded = fx.audio(none)
    score = fx.similarity(pcm, decoded, chapters)
    peak = float(abs(decoded).max())
    check(peak < 1., "decoded AAC clipping")
    ref = grid.pix.bottom(none, len(film))
    burnt = {k: grid.burn_check(none, ref, path_at(folder, k), filters[k], v, F, k) for k, v in captions.items()}
    return dict(status="INTERNAL_COMPARISON_HOLD", human_approved=False, replace_current=False,
                frames=len(film), voice=34, se=23, music=0, pages=33, raw_rgb=RGB_SHA, pcm=PCM_SHA,
                minimum_cosine=score, peak=peak, editions=files, alpha=alpha, subtitle_qa=burnt,
                blockers=["10 missing add placements", "2 secondary scenes unbound",
                          "default sibling traversal and alpha not observed on device",
                          "first pass plus retained cues is editorial, not a runtime cut",
                          "review shared spans before release"])


def finish(folder, build, data):
    film, masks, pcm, chapters, proof, group, captions, filters = data
    hashes = {}
    for lang, cues in captions.items():
        path = folder/f"{F}__{lang}.srt"
        if build:
            cap.assert_srt_round_trip(path, cues)
        check(cap.parse_srt(path) == cues, "unexpected subtitle file")
        hashes[path.name] = file_sha256(path)
    if build:
        encode(folder, film, pcm, filters)
    qa = verify(folder, group, film, pcm, masks, chapters, captions, filters)
    for lang, result in qa["editions"].items():
        hashes[path_at(folder, lang).name] = result["sha256"]
    proof["QA.json"] = history.json_bytes(qa)
    hashes.update({k: sha(blob) for k, blob in proof.items()})
    proof["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items())).encode()
    if build:
        history.save(folder, proof)
    check({p.name for p in folder.iterdir()} == set(hashes) | {"SHA256SUMS.txt"}
          and all((folder/k).read_bytes() == v for k, v in proof.items()), "comparison receipt drift")
    print("QA", qa["minimum_cosine"], qa["alpha"]["before"], qa["alpha"]["after"], sha(proof["SHA256SUMS.txt"]))


def run(root, mode):
    check(mode in ("preflight", "build", "verify"), "unknown mode")
    folder = root/OUT
    check(mode != "build" or not folder.exists(), "refuse overwrite")
    check(mode != "verify" or folder.is_dir(), "missing comparison")
    film, masks, pcm, chapters, proof, group, report, mix, pins = replay(root)
    check(sha(film) == RGB_SHA and sha(pcm) == PCM_SHA, "reconstruction drift")
    captions, filters = subtitles(group, report, mix, chapters, pins)
    shared = repeats(film, pcm, chapters, captions)
    proof.update({"INPUTS.json": history.json_bytes(pins), "SHARED.json": history.json_bytes(shared)})
    print("preflight", len(film), len(pcm), "longest matches",
          {k: max((s["frames"] for s in v), default=0) for k, v in shared.items()}, flush=True)
    data = film, masks, pcm, chapters, proof, group, captions, filters
    if mode == "build":
        with TemporaryDirectory(dir=root, prefix=".ac1103_compare_") as tmp:
            stage = Path(tmp)/"verified"
            stage.mkdir()
            finish(stage, True, data)
            check(not folder.exists(), "output race")
            stage.rename(folder)
    elif mode == "verify":
        finish(folder, False, data)
    if mode != "preflight":
        print(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("preflight", "build", "verify"), required=True)
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
