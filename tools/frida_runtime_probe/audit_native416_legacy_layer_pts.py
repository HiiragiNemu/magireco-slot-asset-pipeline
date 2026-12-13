"""Reconstruct and compare six historical picture pipelines, without writing media."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from importlib import import_module
from pathlib import Path
import re
import shutil
import subprocess

import numpy as np

from . import audit_native416_ass_grid as ass
from .audit_final_media_history import check, sha

geo, history, speech, hub = ass.geo, ass.history, ass.speech, ass.hub
OUT = "native416_legacy_layer_pts_v370_20261213"
NAME = "REVIEW_v23_25groups_skip_01_02_03_05_23_to_28.m3u8"
V368 = "7A23D0AEB633802A5E644327ABDAC79AEB472BA5F8B0AD5F3AAC6F72BBD80035"
V369 = "D091DFEDE904145A5ED6088B9612390A884242841EDD12281A8D43949404B945"
CLEAR = "5D6FABEEEFF90FD53ED1740427E98AFB1C8D7089508EFFB9FA54F5737D6C2D3F"
REUSED = "no_bgm_editions_v216_ac0917_exhaustive_native416_20260824"
GROUPS = {**{k: v[0] for k, v in ass.TARGETS.items()}, 28: "ac0917"}
FF = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error"]
PIXELS = 416*232


def layers(part):
    return part["layers"] if "layers" in part else part["layers_in_render_pass_order_under_to_top"]


def rebuild(n, part, parts):
    """Generate from trusted code and pinned data. Never execute a log line."""
    builder = import_module(".build_"+GROUPS[n]+"_exhaustive_authoritative_longform", __package__)
    frames = part["presentation_frames"]
    visual = part.get("visual_frames", frames)
    under = part.get("underlay_unit_id")
    check(frames >= visual > 0 and (not under or n == 27), "invalid presentation")
    if under:
        size = parts[under]["presentation_frames"]
        graph = [f"[0:v:0]trim=start_frame={size-1}:end_frame={size},setpts=PTS-STARTPTS,"
                 f"tpad=stop_mode=clone:stop={frames-1},trim=end_frame={frames},format=rgb24[base0]"]
    else:
        fmt = "rgba" if n < 25 else "rgb24"
        graph = [f"color=c=black:s=416x232:r=30:d={visual/30:.9f},format={fmt}[base0]"]
    current = "base0"
    for j, row in enumerate(layers(part)):
        if n == 23:
            lines, current = builder._layer_filters(j, j, row, visual, current)
        elif n == 24:
            lines, current = builder.layer_filter_parts(j, j, row, current)
        else:
            lines, current = builder.layer_filter_parts(input_index=j+int(bool(under)), layer_index=j,
                                                        row=row, current=current, event_frames=visual)
        graph.extend(lines)
    hold = f"tpad=stop_mode=clone:stop={frames-visual}," if visual < frames else ""
    graph.append(f"[{current}]{hold}trim=end_frame={frames},setpts=PTS-STARTPTS,format=yuv420p[v]")
    return ";".join(graph)


def ordinal(graph, count, offset):
    """Only change decoded movie clocks, keeping trims, loop resets and starts explicit."""
    check(count > 0 and offset in (0, 1) and graph.endswith("[v]") and graph.count("vflip") == 2*count
          and graph.count("alphamerge") == count and "settb=" not in graph and "asetpts" not in graph,
          "unexpected layer graph")
    for j in range(offset, offset+count):
        for stream, fmt in enumerate(("rgb24", "gray")):
            src = f"[{j}:v:{stream}]format={fmt},vflip"
            check(graph.count(src) == 1, "stream binding")
            graph = graph.replace(src, src+",settb=1/30,setpts=N")
    graph = re.sub(r"setpts=PTS-STARTPTS\+(\d+)/30/TB", r"settb=1/30,setpts=N+\1", graph)
    check("PTS-STARTPTS+" not in graph, "unsupported shift")
    return graph


def compare_log(path, expected, sources, pins):
    history.link(pins, path)
    log = path.read_text(encoding="utf-8-sig")
    head, tail = log.split(" -filter_complex ", 1)
    check(tail.split("[v]", 1)[0]+"[v]" == expected, f"graph drift: {path.name}")
    inputs = re.findall(r' -i "?([^"\s]+\.usm)"?(?= |$)', head)
    check(inputs == [str(src) for src in sources], f"USM order drift: {path.name}")


def register(root, pins, sources, src):
    path = Path(src["path"])
    check(path.resolve(strict=True).is_relative_to(root) and path.suffix == ".usm" and
          (src["frame_rate"], src["color_stream_index"], src["alpha_stream_index"]) == ("30/1", 0, 1)
          and path.stat().st_size == src.get("size_bytes", src.get("size")), f"source contract: {path}")
    digest = history.link(pins, path, src.get("sha256"))
    spec = (src["frame_count"], src["width"], src["height"])
    first, prior = sources.setdefault(digest, (path, spec))
    check(spec == prior, f"alias metadata: {first}")
    return path, digest


def inspect_layers(n, key, part, root, pins, sources, rows):
    paths = []
    for j, layer in enumerate(layers(part)):
        src = layer["source"]
        path, digest = register(root, pins, sources, src)
        paths.append(path)
        rect, viewport = layer.get("virtual_layer_rect_ltrb"), layer.get("physical_viewport_crop_ltrb")
        risk = bool(rect and viewport and rect != viewport)
        rows.append(dict(group=n, unit=key, layer=j, source=str(path), sha256=digest,
                         previous_hash=bool(src.get("sha256")), source_frames=src["frame_count"],
                         width=src["width"], height=src["height"], virtual_rect=rect or "",
                         viewport=viewport or "", check_projection=risk))
    return paths


def collect(root, pins):
    primary, index = ass.indexes(root, pins)
    one, tracks, queue, holds = speech.previous.get_review(root, pins)
    receipt, = geo.readback(root, pins, speech.previous.OUT, speech.V367, ["SUMMARY.json"])
    check(receipt["playlist_sha256"] == sha(hub.playlist(queue)), "unexpected previous playlist")
    history.link(pins, root/hub.HUB/speech.previous.NAME, receipt["playlist_sha256"])
    subs, bound = geo.readback(root, pins, ass.OUT, V369, ["FAMILIES.csv", "MEDIA.csv"])
    jobs, sources, rows = {}, {}, []
    tail = None
    for n, family in GROUPS.items():
        if n == 28:
            parts, sound = speech.previous.evidence(one, tracks, pins)
            folder = Path(sound["source_evidence"]["path"]).parent
            plan = geo.pinned(pins, folder/"manifests"/"PRODUCTION_MANIFEST.json", speech.previous.MANIFEST)
            chapters = plan["chapters"]
            reused = set(plan["validated_intermediate_events_reused_from_staging"])
            check(len(reused) == 9 and reused <= parts.keys(), "reuse drift")
            excluded = ass.ref(pins, plan["inputs"]["loop_authority"])["parent_clock_excluded_occurrences"]
            for row in excluded:
                register(root, pins, sources, row["source"])
            media = geo.keyed(tracks, "edition")
            tail = tail_gate(root, pins, plan, parts)
        else:
            media, _, _, _, scripts, chapters, parts, _ = ass.evidence(primary, index, n, pins)
            folder = scripts["ja"].parent.parent
            reused = set()
            sub, = [s for s in subs if int(s["group"]) == n]
            check(sub["family"] == family and int(sub["changed_pages"]) > 0, "hold basis drift")
            for lang, x in media.items():
                matched, = [a for a in bound if a["family"] == family and a["edition"] == lang]
                check(x["sha256"] == matched["sha256"] and x["review_file"] == matched["final_file"],
                      "v369 media drift")
                holds.append(dict(group=n, family=family, edition=lang, path=x["review_file"],
                                  sha256=x["sha256"], status="HOLD_REVIEW_AND_UPLOAD",
                                  reason="INHERITED_LAYER_CLOCK_AND_ASS_BOUNDARIES"))
        tasks = []
        for c in chapters:
            key = c.get("unit_id", c["event"])
            part = parts[key]
            check(c["end_frame_exclusive"]-c["start_frame"] == part["presentation_frames"], "chapter drift")
            paths = inspect_layers(n, key, part, root, pins, sources, rows)
            graph = rebuild(n, part, parts)
            stem = key.replace("@", "__on__")+(".nut" if n == 27 else "")
            logroot = folder
            if key in reused:
                logroot = root/REUSED
                rel = Path("intermediate")/"events"/(key+".mp4")
                check((folder/rel).samefile(logroot/rel), "reused unit identity")
                history.link(pins, folder/rel)
            log = logroot/"verification"/"commands"/f"render_{stem}.txt"
            compare_log(log, graph, paths, pins)
            offset = int(bool(part.get("underlay_unit_id")))
            fixed = ordinal(graph, len(paths), offset)
            if offset:
                under = folder/"intermediate"/"units"/(part["underlay_unit_id"].replace("@", "__on__")+".nut")
                history.link(pins, under)
                paths.insert(0, under)
            tasks.append((key, c, paths, graph, fixed, offset, log))
        check(len(tasks) == len(parts) == len({x[0] for x in tasks}), "missing unit")
        jobs[n] = (Path(media["none"]["review_file"]), tasks)
    keep = [x for x in queue if x["group"] not in GROUPS]
    check(len(keep) == 25 and len(holds) == 30 and not set(GROUPS.values()) & {x["family"] for x in keep}
          and not {x["sha256"] for x in holds} & {x["sha256"] for x in keep}
          and len({x["path"] for x in holds}) == 30 and len(rows) == 913, "queue mismatch")
    check(tail and sha(history.json_bytes(rows)) == LAYER_SET, "source identity moved between layers")
    return keep, holds, jobs, sources, rows, tail


def tail_gate(root, pins, plan, parts):
    cuts, audio = geo.readback(root, pins, speech.OUT, V368, ["CUTS.csv", "AUDIO.csv"])
    tail = ass.ref(pins, plan["inputs"]["audience_tail_authority"])
    ida = geo.pinned(pins, Path(tail["inputs"]["ida_evidence"]["path"]), CLEAR)
    logic = ida["mechanism_decision"]
    check(ida["binary"]["sha256"] == geo.duo.abi.GAME and logic["previous_frame_carry"] is False
          and logic["implicit_last_movie_frame_hold"] is False
          and logic["final_scene_output_when_no_cut_draws"] == "opaque_black_after_final_target_clear",
          "unknown clear policy")
    key = "ac0917_006"
    cut, = [c for c in cuts if c["event"] == key]
    fx, = [x for x in audio if x["event"] == key and x["request"] == "865" and x["bus"] == "SE"]
    spans = sorted((s["event_start_frame"], s["event_end_frame_inclusive"]+1)
                   for layer in layers(parts[key]) for s in layer["loop_aware_render_segments"])
    check(spans == [(0, 36), (36, 84)] and int(fx["start"]) == int(cut["start_frame"])*speech.SPF,
          "button schedule drift")
    end = spans[-1][-1]
    samples = int(fx["end"])-int(fx["start"])-end*speech.SPF
    check(0 < samples <= (parts[key]["presentation_frames"]-end)*speech.SPF, "tail outside timeline")
    return dict(event=key, movie_end_exclusive=end, old_global_start=int(cut["old_start"])+end,
                draft_global_start=int(cut["start_frame"])+end, se865_remaining_samples=samples)


DEMUX = rb"\[in#\d+/usm @ [0-9a-fA-Fx]+\] Error during demuxing: Invalid data found when processing input"
CHANNELS = (b"@SFV", b"@ALP")
SOURCE_SET = "359E56B795BDF44F0D6F2884FDF37127095C02188FB0DCEF744B1282A38A6962"
LAYER_SET = "E1FF0AEF88777F03A9ACD0F04A1FF01F599C81AA911FFD1F73AA26A398D55285"


def elementary(data, frames):
    """Inspect both CRI chunk clocks and preserve the MPEG payload in packet order."""
    streams = {name: bytearray() for name in CHANNELS}
    ticks = {name: [] for name in CHANNELS}
    ended, off, audio = set(), 0, 0
    while off < len(data):
        header = data[off:off+32]
        tag = header[:4]
        check(len(header) == 32 and (tag == b"CRID" if not off else tag in (*CHANNELS, b"@SFA")),
              "unexpected USM header")
        size = int.from_bytes(header[4:8], "big")+8
        pad = int.from_bytes(header[10:12], "big")
        check(header[9] == 24 and 32+pad <= size <= len(data)-off and tag not in ended, "USM packet extent")
        body = data[off+32:off+size-pad]
        if header[15] == 0:
            if tag in ticks:
                check(int.from_bytes(header[20:24], "big") == 3000 and body, "packet clock")
                ticks[tag].append(int.from_bytes(header[16:20], "big"))
                streams[tag].extend(body)
            elif tag == b"@SFA":
                audio += 1  # Metadata only; never map USM audio into no-BGM.
        elif header[15] == 2 and body.startswith(b"#CONTENTS END"):
            ended.add(tag)
        off += size
    expected = [j*999//10 for j in range(frames)]
    check(frames >= 2 and all(tag in ended and ticks[tag] == expected for tag in CHANNELS),
          "movie packet counts or clocks changed")
    return streams, audio


def demux_notes(stderr):
    errors = stderr.splitlines()
    check(all(re.fullmatch(DEMUX, x) for x in errors), f"unexpected media error: {stderr[:300]!r}")
    return len(errors)


def decode_clock(data, spec, streams=2):
    count, width, height = spec
    ticks, identities = [[] for _ in range(streams)], [[] for _ in range(streams)]
    for j in range(streams):
        check(f"#dimensions {j}: {width}x{height}" in data and f"#tb {j}: 1/30" in data, "video metadata")
    for line in data.splitlines():
        if line.startswith("#"):
            continue
        seq, _, tick, duration, size, digest = [x.strip() for x in line.split(",")]
        j = int(seq)
        check(0 <= j < streams and int(duration) == 1 and int(size) == width*height*3//2
              and re.fullmatch("[a-f0-9]{64}", digest), "unexpected YUV frame")
        ticks[j].append(int(tick))
        identities[j].append(digest)
    check(count >= 2 and all(len(x) == count and x == ticks[0] for x in ticks), "color/alpha clock mismatch")
    if ticks[0] == list(range(count)):
        return "ORDINAL", identities
    check(ticks[0] == [0, *range(2, count+1)], "unclassified PTS")
    return "MISSING_TICK_1", identities


def probe(item):
    digest, (path, spec) = item
    raw = path.read_bytes()
    check(sha(raw) == digest, "source changed during audit")
    streams, audio = elementary(raw, spec[0])
    out = ["-fps_mode", "passthrough", "-f", "framehash", "-"]
    cmd = [*FF, "-i", str(path), "-map", "0:v:0", "-map", "0:v:1", *out]
    run = subprocess.run(cmd, capture_output=True, check=True, timeout=90)
    errors = demux_notes(run.stderr)
    status, identities = decode_clock(run.stdout.decode("ascii"), spec)
    if errors:
        # No silent tolerance: for each USM error, replay BOTH elementary streams in strict mode.
        for j, tag in enumerate(CHANNELS):
            strict = subprocess.run([*FF, "-xerror", "-f", "mpegvideo", "-i", "pipe:0", *out],
                                    input=streams[tag], capture_output=True, check=True, timeout=90)
            _, hashes = decode_clock(strict.stdout.decode("ascii"), spec, 1)
            check(not strict.stderr and hashes[0] == identities[j], f"independent decode mismatch: {path}")
    color, alpha = (sha("".join(t).encode()) for t in identities)
    return dict(sha256=digest, representative=str(path), frames=spec[0], width=spec[1], height=spec[2],
                streams=2, color_alpha_clock=status, embedded_audio_packets=audio, demux_errors=errors,
                elementary_replay="MATCH_BOTH" if errors else "NOT_REQUIRED", color_frames=color, alpha_frames=alpha)


FRAME = PIXELS*3//2


def render(paths, graph, frames, errors):
    inputs = [item for path in paths for item in ("-i", str(path))]
    cmd = [*FF, *inputs, "-filter_complex", graph, "-map", "[v]", "-fps_mode", "passthrough",
           "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"]
    done = subprocess.run(cmd, capture_output=True, check=True, timeout=180)
    check(demux_notes(done.stderr) <= sum(path in errors for path in paths)
          and len(done.stdout) == frames*FRAME, f"unverified replay or length drift: {paths[0]}")
    return np.frombuffer(done.stdout, np.uint8).reshape(frames, FRAME)


@contextmanager
def published(path):
    cmd = [*FF, "-xerror", "-i", str(path), "-map", "0:v:0", "-fps_mode", "passthrough",
           "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as stream:
        try:
            yield stream.stdout
            check(not stream.stdout.read(1) and stream.wait(timeout=30) == 0, "extra frames or decode error")
        finally:
            if stream.poll() is None:
                stream.kill()
                stream.wait()


def measure(old, new, actual):
    check(old.shape == new.shape == actual.shape and len(old) > 0, "unpaired pictures")
    def sae(a, b):
        return np.abs(np.subtract(a, b, dtype=np.int16)).sum(axis=1)
    delta, before, after = np.concatenate([
        np.stack([sae(old[s], new[s]), sae(old[s], actual[s]), sae(new[s], actual[s])])
        for s in (slice(i, i+32) for i in range(0, len(old), 32))
    ], axis=1)
    changed = delta != 0
    large = delta >= old.shape[1]*2
    check((np.abs(before-after) <= delta).all(), "inconsistent distances")
    return dict(changed=int(changed.sum()), closer_old=int((before < after).sum()),
                closer_ordinal=int((after < before).sum()), changed_ties=int((changed & (before == after)).sum()),
                delta_ge_2=int(large.sum()), ge_2_closer_old=int(((before < after) & large).sum()),
                ge_2_closer_ordinal=int(((after < before) & large).sum()),
                total_abs_difference=int(delta.sum()), mae_to_old=round(float(before.sum())/old.size, 6),
                mae_to_ordinal=round(float(after.sum())/old.size, 6))


def clear_start(array):
    visible = np.flatnonzero((array[:, :PIXELS] > 20).any(axis=1))
    check(len(visible), "empty comparison")
    return int(visible[-1])+1


def compare_family(n, job, errors):
    path, tasks = job
    rows = []
    with published(path) as stream:
        for key, c, paths, graph, fixed, offset, log in tasks:
            length = c["end_frame_exclusive"]-c["start_frame"]
            raw = stream.read(length*FRAME)
            check(len(raw) == length*FRAME, f"short release: {key}")
            actual = np.frombuffer(raw, np.uint8).reshape(length, FRAME)
            old = render(paths, graph, length, errors)
            new = render(paths, fixed, length, errors)
            m = measure(old, new, actual)
            clear = [clear_start(x) for x in (actual, old, new)] if key == "ac0917_006" else [""]*3
            rows.append(dict(group=n, family=GROUPS[n], unit=key, start=c["start_frame"], frames=length,
                             layers=len(paths)-offset, retained_previous_underlay=offset, **m,
                             clear_published=clear[0], clear_old=clear[1], clear_ordinal=clear[2],
                             old_graph_sha=sha(graph.encode()), ordinal_graph_sha=sha(fixed.encode()),
                             published_sha=sha(raw), old_yuv_sha=sha(old), ordinal_yuv_sha=sha(new), command=str(log)))
            del actual, raw, old, new
    stats = aggregate(n, rows)
    print(stats, flush=True)
    return rows, stats


def aggregate(n, rows):
    totals = {k: sum(x[k] for x in rows) for k in (
        "frames", "layers", "changed", "closer_old", "closer_ordinal", "changed_ties", "delta_ge_2",
        "ge_2_closer_old", "ge_2_closer_ordinal", "retained_previous_underlay")}
    check(totals["closer_old"]+totals["closer_ordinal"]+totals["changed_ties"] == totals["changed"]
          and totals["changed"] <= totals["frames"], "comparison accounting")
    return dict(group=n, family=GROUPS[n], units=len(rows),
                affected_units=sum(x["changed"] > 0 for x in rows), **totals)


def audit(root):
    pins = {}
    history.link(pins, Path(shutil.which("ffmpeg")).resolve(strict=True))
    keep, held, jobs, sources, rows, tail = collect(root, pins)
    check(sha("".join(sorted(sources)).encode()) == SOURCE_SET, "raw USM binding drift")
    with ThreadPoolExecutor(5) as pool:
        clocks = list(pool.map(probe, sources.items()))
    lookup = {x["sha256"]: x for x in clocks}
    active = {row["sha256"] for row in rows}
    for x in clocks:
        x["in_render"] = x["sha256"] in active
    errors = {Path(x["source"]) for x in rows if lookup[x["sha256"]]["demux_errors"]}
    check(all(x["color_alpha_clock"] == "MISSING_TICK_1" for x in clocks), "unexpected source clock")
    print(len(clocks), "sources checked", flush=True)
    with ThreadPoolExecutor(3) as pool:
        futures = [pool.submit(compare_family, n, job, errors) for n, job in jobs.items()]
        results = [f.result() for f in futures]
    units = [u for batch, _ in results for u in batch]
    families = [s for _, s in results]
    check(all(x["ge_2_closer_old"] == x["delta_ge_2"] > 0 for x in families), "inspect replay direction")
    button, = [x for x in units if x["unit"] == tail["event"]]
    check(button["clear_ordinal"] == tail["movie_end_exclusive"] and
          button["clear_published"] == button["clear_old"] == 85, "button clearance not reproduced")
    tail.update(ordinal_black_frames=button["frames"]-button["clear_ordinal"],
                old_black_frames=button["frames"]-button["clear_old"])
    data = hub.playlist(keep)
    total = {k: sum(x[k] for x in families) for k in (
        "units", "affected_units", "frames", "layers", "changed", "closer_old", "closer_ordinal", "changed_ties",
        "delta_ge_2", "ge_2_closer_old", "ge_2_closer_ordinal", "retained_previous_underlay")}
    check(total["frames"] == 68620 and total["units"] == 324 and total["layers"] == len(rows), "incomplete")
    recovered = sum(c["elementary_replay"] == "MATCH_BOTH" for c in clocks)
    summary = dict(status="HOLD_REVIEW_AND_UPLOAD", **total, sources=len(clocks), render_sources=len(active),
                   raw_paths=len({x["source"] for x in rows}), matched_demux_errors=recovered,
                   clock_pairs=sum(x["frames"] for x in clocks), ac0917_button=tail,
                   embedded_audio_not_used=sum(x["embedded_audio_packets"] > 0 for x in clocks),
                   projection_checks=sum(x["check_projection"] for x in rows), media_changed=False,
                   review_groups=len(keep), first_watch_seconds=sum(int(x["frame_count"]) for x in keep)/30,
                   first_watch_editions=dict(Counter(x["edition"] for x in keep)), eligible_files=79-len(held),
                   held_files=len(held), held_groups=sorted({x["group"] for x in held}),
                   playlist_sha256=sha(data), new_playlist=str(root/hub.HUB/NAME), earlier_playlist_retained=True,
                   human_approved=False, upload=False, reference="Published NONE YUV420; not a runtime capture",
                   limit="Clock-only differential; old underlays fixed. No animation, geometry or voice approval.")
    report = speech.previous.policy.outputs(summary, pins, FAMILIES=families, UNITS=units, LAYERS=rows,
                                            SOURCE_CLOCKS=clocks, HOLDS=held, FIRST_WATCH=keep)
    return data, report


def run(root, mode):
    data, report = audit(root)
    folder, target = root/OUT, root/hub.HUB
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, report)
        check((target/"CURRENT_REVIEW").resolve(strict=True) == (target/"releases"/hub.RELEASE).resolve(strict=True),
              "wrong review generation")
        history.save(target, {NAME: data})
    if mode != "preflight":
        check((target/NAME).read_bytes() == data and all((folder/k).read_bytes() == v for k, v in report.items()),
              "audit drift")
        paths = [Path(x) for x in data.decode().splitlines() if not x.startswith("#")]
        check(len(set(paths)) == len(paths) == 25 and all(p.is_file() for p in paths), "review link drift")
    print(report["SUMMARY.json"].decode(), sha(report["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
