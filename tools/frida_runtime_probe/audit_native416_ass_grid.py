"""Check five inherited ASS edits against the certified v23 stream and exact parent clocks.

Produces script-only corrections. No edit of the review release or previous scripts.
"""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

import numpy as np

from . import audit_ac0917_splice_grid as speech
from . import build_native416_review_playlist as hub
from .audit_final_media_history import check, sha
from .resolve_ac6007_event_audio_authority import extract_callback_occurrences

geo, history, clock = speech.geo, speech.history, speech.clock
OUT = "native416_ass_grid_v369_20261213"
TARGETS = {
    23: ("ac4903", 12, "C7473C8A7A4FA6BBB1F6EAD01E3CB8F22F48494B97E013C626A718A05EDBBBCF"),
    24: ("ac6007", 20, "8EF084755986CF783F60F1141A68538E1D06E6AB9AFAEA0CE98A04FB1CE61244"),
    25: ("ac0915", 15, "00E4FEFD581C1F28AD456B0EE635B14F358142582113400BFED7A79BA8744612"),
    26: ("ac4902", 40, "97CC913FCA113DE866361F4A260BFA72A9C22A2828E2D8DF24BB4898409201A8"),
    27: ("ac4901", 56, "8FD2F25C1A99A8EE75B768819F3AC9983B7AA5387A66D973633FE0D2E8873757"),
}
PARENT = {
    "ac4903": "same_run_parent_DGM_event_global_Z2D_key_plus_exact_child_callback_frame_0",
    "ac6007": "static_parent_gfd_z2d_event_global_start_plus_exact_child_callback_frame_0",
    **{f: v+"_exact_event_global_parent_host_start_plus_exact_child_callback_frame_0"
       for f, v in [("ac0915", "v178_v179"), ("ac4902", "v187_v188"), ("ac4901", "v195_v198")]},
}
LANG = ("ja", "zh")
STABLE = "settb=1/30000,setpts=N*1000+1,ass=filename={name},settb=1/30,setpts=N"


def indexes(root, pins):
    h = root/hub.HUB
    release = (h/"releases"/hub.RELEASE).resolve(strict=True)
    check((h/"CURRENT_REVIEW").resolve(strict=True) == release and release.is_relative_to(h.resolve()),
          "unexpected active release")
    primary = geo.pinned(pins, release/"ONE_PER_GROUP.csv", hub.PRIMARY)
    index = geo.pinned(pins, release/"HUMAN_REVIEW_INDEX.csv", hub.INDEX)
    check(len(primary) == 35 and len(index) == 79, "index changed")
    return primary, index


def ref(pins, link):
    return geo.pinned(pins, Path(link["path"]), link["sha256"])


def evidence(primary, index, n, pins):
    family, count, expected = TARGETS[n]
    row = primary[n-1]
    check(row["family"] == family, "review group changed")
    current = geo.pinned(pins, Path(row["evidence_path"]), row["evidence_sha256"])
    mix = ref(pins, current["source_evidence"]) if n == 27 else current
    check(mix["family"] == family and mix["strict_no_bgm"] is True and
          mix["blocked_p16_p17_p18_leak_count"] == mix["child_local_only_timing_leak_count"] == 0
          and mix["publication_approved"] is False, "unsafe predecessor")
    link = mix["source_evidence"]
    if n == 26:  # v272 reuses pictures from v265, never roll back its revised audio.
        link = ref(pins, link)["source_evidence"]
    original = ref(pins, link)
    folder = Path(link["path"]).parent/"manifests"
    plan = folder/"PRODUCTION_MANIFEST.json"
    doc = geo.pinned(pins, plan, history.link(pins, plan))
    if n in (23, 24):
        authority = doc["authority"]
        units = Path(authority if n == 23 else authority["path"])
    else:
        units = folder/("UNIT_MANIFESTS.json" if n == 27 else "EVENT_MANIFESTS.json")
    scripts = {lang: folder/f"{family}_exhaustive_{lang}.ass" for lang in LANG}
    # Fixed-width digests, in this order: plan, event authority, JA, ZH.
    actual = "".join(history.link(pins, p) for p in (plan, units, *scripts.values()))
    check(sha(actual.encode("ascii")) == expected and doc["family"] == family, "source set drift")
    data = geo.pinned(pins, units, pins[str(units)])
    parts = data.get("event_manifests", data)
    chapters = doc["chapters"]
    check(chapters == (mix.get("chapters") or mix["mix"]["chapters"]) and len(parts) == len(chapters)
          and doc["subtitle_cue_count"] == dict.fromkeys(LANG, count), "edited length drift")
    clock.grid(chapters, int(row["frame_count"]))
    nodes = {}
    if n == 23:
        for e, hosts in data["runtime_event_bindings"].items():
            for x in hosts["captions"]:
                nodes[e, x["z2d_name"]] = (x["event_global_start_frame"], x["event_global_end_frame_inclusive"])
    if n == 24:
        sound = ref(pins, data["inputs"]["audio_authority"])
        runs, _ = extract_callback_occurrences(ref(pins, sound["inputs"]["presentation_authority"]))
        for x in runs:
            nodes[x["event"], x["z2d_name"]] = (x["start_frame"], x["end_frame_inclusive"])
    media = geo.keyed([x for x in index if x["review_group_id"] == row["review_group_id"]], "edition")
    check(set(media) == {"none", *LANG}, "lost edition")
    return media, current, mix, original, scripts, chapters, parts, nodes


def check_media(media, current, mix, original, pins):
    rows, sources = [], {}
    for lang, item in media.items():
        path = Path(item["review_file"])
        count = int(item["frame_count"])
        x, = [m for m in current["media"] if m["edition"] == lang]
        src, = [m for m in original["media"] if m["edition"] == lang]
        check(x["sha256"] == item["sha256"] and x["frame_count"] == count and path.samefile(item["source_file"])
              and Path(x["path"]).samefile(path) and item["audio_profile"] == "no_bgm"
              and item["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and item["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES", "unsafe release")
        history.link(pins, path, x["sha256"])
        before = Path(src["path"])
        history.link(pins, before, src["sha256"])
        track, _ = speech.pts.probe(path, count)
        source_track, _ = speech.pts.probe(before, count)
        check(track["exact"] and source_track["shifted_frames"] == 0 and
              track["time_base"] == source_track["time_base"] == "1/15360", "different frame clocks")
        prior = mix["checks"][lang]
        if mix is not current:
            older, = [m for m in mix["media"] if m["edition"] == lang]
            check(current["checks"][lang]["action"] == "stream_copy"
                  and older["sha256"] == current["checks"][lang]["previous_sha256"], "not a stream copy")
        video = clock.stream_sha(path, "v:0")
        audio = clock.stream_sha(path, "a:0")
        check(video == clock.stream_sha(before, "v:0") == prior.get("picture_sha256", prior.get("h264_sha256"))
              and audio == prior["aac_sha256"] and clock.clean(clock.packets(path, count)), "stream drift")
        sources[lang] = path
        rows.append(dict(family=item["family"], edition=lang, frames=count, final_file=str(path),
                         sha256=x["sha256"], h264=video, aac=audio, pts=track["pts_sha256"]))
    check(len({x["aac"] for x in rows}) == len({x["pts"] for x in rows}) == 1, "edition divergence")
    return sources, rows


def host_span(nodes, part, page):
    name = page["z2d_name"]
    if nodes:
        a, b = nodes[part["event"], name]
    elif page["voice_request_id"] == 8209:
        layers = [x for x in part["layers"] if x["parent_z2d"] == name]
        check(name == "ac8002_chance_btn_mokyu" and len(layers) == 2, "button identity")
        a, b = min(x["event_start_frame"] for x in layers), max(x["event_end_frame_inclusive"] for x in layers)
    else:
        node, = [x for x in part["non_movie_text_z2d_nodes"] if x["node"] == name]
        a, b = node["event_global_start_frame"], node["event_global_end_frame_inclusive"]
    check(0 <= a <= b and a == page["start_frame"] and b == page.get("parent_host_end_frame_inclusive", b),
          "host mismatch")
    return a, b+1


def source_span(family, start, extent, host, voice):
    a, end = host
    samples = voice["samples"]
    check(voice["basis"] == PARENT[family] and voice["bus"] == "VOICE" and samples > 0
          and (start+a)*1600 == voice["destination_sample"], "voice is not on the event grid")
    b = max(end, a+(samples+1599)//1600)
    check(0 <= a < end <= b <= extent, "page or voice outside chapter")
    return start+a, start+b


def script_frame(ms):
    # Old producers round first to milliseconds, then ASS centiseconds.
    t = round(round(ms)/10)*10
    frame = speech.first_visible(t)
    # Predict truncated libass time; the actual renderer is verified separately.
    return frame, frame+int(int((frame*512)*(1/15360)*1000) < t)


def layout(n, mix, chapters, parts, nodes, pins, lengths):
    f, total, _ = TARGETS[n]
    voices = {(x["chapter"], x.get("request_id", x.get("request"))): x
              for x in mix["mix"]["cues"] if x["bus"] == "VOICE"}
    check(len(voices) == sum(x["bus"] == "VOICE" for x in mix["mix"]["cues"]) == total, "ambiguous cues")
    pages = []
    for i, chapter in enumerate(chapters, 1):
        unit = chapter.get("unit_id", chapter["event"])
        part = parts[unit]
        base = chapter["start_frame"]
        check(part["event"] == chapter["event"] and part["presentation_frames"] ==
              chapter["end_frame_exclusive"]-base, "unit mismatch")
        for page in part["subtitles"]:
            request = page["voice_request_id"]
            voice = voices.pop((i, request))
            cue, = [x for x in part["retained_audio"] if x["request_id"] == request]
            check(cue["timing_evidence"] == voice["basis"] and cue["sound_id"] == voice["sound_id"]
                  and voice.get("unit", unit) == unit and cue["z2d_name"] == page["z2d_name"]
                  and cue["start_frame"] == page["start_frame"] and cue["volume_kind_value"] == 2,
                  "changed source clock")
            src = voice["source"]
            refpath, digest = (src["path"], src["sha256"]) if isinstance(src, dict) else (src, voice["sha256"])
            path = Path(refpath)
            history.link(pins, path, digest)
            check(Path(cue.get("ogg_path") or cue["official_source"]["path"]).samefile(path), "changed recording")
            if digest not in lengths:
                lengths[digest] = len(clock.audio(path))
            check(lengths[digest] == voice["samples"], "truncated recording")
            a, b = source_span(f, base, part["presentation_frames"], host_span(nodes, part, page), voice)
            first, onset = script_frame(a*1000/30)
            last, exit_frame = script_frame(base*1000/30+page["end_ms"])
            check(0 <= onset-a <= 1 and abs(exit_frame-b) <= 1, "unexpected offset: investigate separately")
            if request == 8340:
                check(part["event"] in ("ac4902_003", "ac4902_059") and page["zh"] == "黑羽：可恶！"
                      and page["ja"] == "黒羽：くそっ！", "speaker drift")
            pages.append(dict(family=f, group=n, page=len(pages)+1, unit=unit, event=part["event"], request=request,
                              sound=voice["sound_id"], recording=digest, start_sample=voice["destination_sample"],
                              samples=voice["samples"], old_start=first, old_end=last,
                              rendered_start=onset, rendered_end=exit_frame, new_start=a, new_end=b,
                              start_cs=speech.cs_for_frame(a), end_cs=speech.cs_for_frame(b),
                              start_error=onset-a, end_error=exit_frame-b, retained=True,
                              ja=page["ja"], zh=page["zh"], end_ms=page["end_ms"], base=base,
                              basis=voice["basis"]))
    check(not voices and len(pages) == total, "orphan dialogue")
    return pages


def script_bytes(path, lang, pages):
    lines = [s for s in path.read_text(encoding="utf-8-sig").splitlines() if s.startswith("Dialogue: ")]
    for x, line in zip(pages, lines, strict=True):
        a = speech.old._ass_time(round(x["new_start"]*1000/30))
        b = speech.old._ass_time(round(x["base"]*1000/30+x["end_ms"]))
        text = speech.old._ass_text(x[lang])
        check(line == f"Dialogue: 0,{a},{b},Default,,0,0,0,,{text}", "wrong script or text")
    return speech.project_ass(path, pages)


def expression(points):
    # Balanced tree, not a long left-associative expression (ffmpeg depth limit).
    if len(points) == 1:
        return f"eq(n,{points[0]})"
    check(len(points) > 1, "empty sample")
    mid = len(points)//2
    return "("+expression(points[:mid])+"+"+expression(points[mid:])+")"


def sample(path, points, script=None, stable=False):
    check(points and min(points) >= 0 and sorted(set(points)) == points, "sample order")
    filters = []
    if script:
        check(script.name in {f+"_exhaustive_"+l+".ass" for f in PARENT for l in LANG}, "unsafe ASS basename")
        filters.append((STABLE if stable else "ass=filename={name}").format(name=script.name))
    filters.extend(["select='"+expression(points)+"'", "extractplanes=y", "crop=416:148:0:84"])
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-i", str(path), "-an",
                                   "-vf", ",".join(filters), "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                                  cwd=script.parent if script else None)
    return np.frombuffer(raw, "u1").reshape(len(points), 148, 416)


def active(pages, k, frame):
    return tuple(x["page"] for x in pages if x[k+"_start"] <= frame < x[k+"_end"])


def points_for(pages, count):
    boundaries = {x[k+edge] for x in pages for k in ("old", "rendered", "new") for edge in ("_start", "_end")}
    points = {n+d for n in boundaries for d in (-1, 0, 1) if 0 <= n+d < count}
    # Include at least one interior frame of each overlap or gap.
    edges = sorted(boundaries | {0, count})
    points.update((a+b)//2 for a, b in zip(edges, edges[1:]) if a < b)
    return sorted(points)


def check_pixels(points, pages, clean, expected, actual, corrected):
    rows = []
    for frame, raw, orig, result, fixed in zip(points, clean, expected, actual, corrected, strict=True):
        prior, updated = (active(pages, k, frame) for k in ("rendered", "new"))
        mask = np.abs(orig.astype("i2")-raw) > 48
        new_mask = np.abs(fixed.astype("i2")-raw) > 48
        check((mask.sum() > 80) == bool(prior) and (new_mask.sum() > 80) == bool(updated),
              f"missing caption at {frame}")
        err = np.abs(result.astype("i2")-orig)
        loss = float(err[mask].mean()) if prior else 0.
        check(loss < 10 and (err > 70).sum() < 60, f"delivery differs at {frame}: {loss}")
        changed = int((np.abs(fixed.astype("i2")-orig) > 48).sum())
        check((changed > 80) == (prior != updated), f"page identity changed at {frame}")
        rows.append(dict(frame=frame, original="|".join(map(str, prior)), revised="|".join(map(str, updated)),
                         glyph_mae=round(loss, 5), changed_pixels=changed))
    return rows


def prepare(root, n, primary, index, pins, lengths):
    family = TARGETS[n][0]
    media, current, mix, original, scripts, chapters, parts, nodes = evidence(primary, index, n, pins)
    pages = layout(n, mix, chapters, parts, nodes, pins, lengths)
    files = {p.name: script_bytes(p, lang, pages) for lang, p in scripts.items()}
    intervals = {(i["page"], j["page"]) for i in pages for j in pages if i["page"] < j["page"]
                 and max(i["new_start"], j["new_start"]) < min(i["new_end"], j["new_end"])}
    check((n == 24) == bool(intervals), "unexpected overlapping group")
    summary = dict(group=n, family=family, pages=len(pages), original_late_starts=sum(x["start_error"] for x in pages),
                   early_ends=sum(x["end_error"] == -1 for x in pages),
                   late_ends=sum(x["end_error"] == 1 for x in pages),
                   renderer_only_edges=sum((x["old_start"] != x["rendered_start"])+
                                           (x["old_end"] != x["rendered_end"]) for x in pages),
                   changed_pages=sum(bool(x["start_error"] or x["end_error"]) for x in pages),
                   overlapping_pairs=len(intervals))
    return files, summary, pages, media, current, mix, original, scripts


def audit(root, metadata=False):
    pins, lengths, output, families, tracks, all_pages, edges = {}, {}, {}, [], [], [], []
    primary, index = indexes(root, pins)
    binary = root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so"
    history.link(pins, binary, geo.duo.abi.GAME)
    with TemporaryDirectory(dir=root, prefix="ass_grid_check_") as folder:
        for n in TARGETS:
            files, summary, pages, media, current, mix, original, scripts = prepare(root, n, primary, index, pins, lengths)
            output.update(files)
            all_pages.extend(pages)
            families.append(summary)
            print(summary, flush=True)
            if metadata:
                continue
            sources, rows = check_media(media, current, mix, original, pins)
            tracks.extend(rows)
            points = points_for(pages, rows[0]["frames"])
            clean = sample(sources["none"], points)
            for lang, script in scripts.items():
                proposed = Path(folder)/script.name
                proposed.write_bytes(files[script.name])
                expected = sample(sources["none"], points, script)
                actual = sample(sources[lang], points)
                fixed = sample(sources["none"], points, proposed, True)
                tests = check_pixels(points, pages, clean, expected, actual, fixed)
                edges.extend(dict(group=n, family=summary["family"], lang=lang, **x) for x in tests)
                del expected, actual, fixed
            del clean
    _, buses = clock.read_sound_divide_values(binary, {x["sound"] for x in all_pages})
    check(all(clock.VOLUME_BUS[buses[x["sound"]]] == "VOICE" for x in all_pages), "wrong sound bus")
    check(len(all_pages) == 143 and {x["event"] for x in all_pages if x["request"] == 8340}
          == {"ac4902_003", "ac4902_059"}, "lost page or speaker")
    if metadata:
        return {}
    totals = {k: sum(x[k] for x in families) for k in ("pages", "original_late_starts", "early_ends", "late_ends",
                                                       "changed_pages", "renderer_only_edges", "overlapping_pairs")}
    summary = dict(status="INTERNAL_SUBTITLE_REPAIR_ONLY", family_count=len(families), scripts=len(output),
                   streams_rechecked=len(tracks), unique_voice_sources=len(lengths), original_media_modified=False,
                   review_changes=0, human_approved=False, publishable=False, stable_filter=STABLE,
                   frame_language_checks=len(edges), changed_frame_languages=sum(x["changed_pixels"] > 80 for x in edges),
                   maximum_glyph_mae=max(x["glyph_mae"] for x in edges), **totals)
    out = speech.previous.policy.outputs(summary, pins, FAMILIES=families, PAGES=all_pages, MEDIA=tracks, EDGES=edges)
    out.update(output)
    out["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(out.items())
                                    if k != "SHA256SUMS.txt").encode()
    return out


def run(root, mode):
    report = audit(root, metadata=mode == "metadata")
    if not report:
        return
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, report)
    if mode in ("save", "verify"):
        check(all((folder/k).read_bytes() == v for k, v in report.items()), "evidence drift")
    print(report["SUMMARY.json"].decode(), sha(report["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("metadata", "preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
