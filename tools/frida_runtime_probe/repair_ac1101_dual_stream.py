"""Private comparison only: replay ac1101's selected 13 chapters with source-over instead of screen.

Reuses the v21 edit duration, unchanged AAC and the bound SRT. Authored first
pass only; not a decision to repeat a logo, extend a prompt or add a sound.
"""
import argparse
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from . import audit_native416_overlay_channels as overlay
from . import repair_ac1102_voice_captions as cap
from . import report_final_media_history as history
from . import verify_slot_alpha_transfer as abi
from .audit_final_media_history import check, file_sha256, sha
from .audit_native416_shared_endings import pinned

sec = overlay.sec
fx = overlay.fx
OUT = "native416_ac1101_dual_stream_comparison_v329_20261213"
PLAN = "E0A3CE5CD6AD0A9352BF03B401AF405432FECECAB082A9297176572F003EEE8A"
AUTH = "FFEDCB29C3EACEEDB0C5007A0A217673E2586EBC176B803BDD879EAF7AB110BE"
GDP = "C4D00716B882D9DEBB69AC2974C1BF94C906E8AB2CD208EF13E36B75F91C761D"
ABI_SUMS = "02911435D6AE0EB2F7F572F94795BF8320964C51ECC905079AB466429AC43D46"
REPLAY_SHA = "01DC3AF50CFE2AA3ADF47C68C1AFCF22DC2F3E982C588D9AB0AFF2A3F8679DD7"
EFFECTS = "0BD6E5EDB23F4C9CDD0DC1DCF1074591CE563D8568F836A79E91C90D32172A8A"
LANG = ("none", "ja", "zh")
FAMILY = "ac1101"
FRAMES = 2851


def prior(root, pins):
    # Offline replay does not require restarting or reconnecting the emulator.
    folder = root/abi.OUT
    history.link(pins, folder/"SHA256SUMS.txt", ABI_SUMS)
    for line in (folder/"SHA256SUMS.txt").read_text().splitlines():
        digest, name = line.split()
        history.link(pins, folder/name, digest)
    for name, blob in abi.local(root).items():
        check(blob == (folder/name).read_bytes(), "ABI proof changed")
    history.link(pins, fx.PLAN, PLAN)
    groups = fx.read_plan(fx.PLAN)["groups"]
    group = groups[5]
    ref = group["evidence"]
    report = pinned(pins, Path(ref["path"]), ref["sha256"])
    check(len(groups) == 35 and group["family"] == FAMILY, "wrong v21 group")
    fx.validate(group, report)
    for m in group["media"]:
        history.link(pins, Path(m["path"]), m["sha256"])
    trace = report["mix"]
    old = Path(next(m["path"] for m in group["media"] if m["edition"] == "none"))
    effects = [x for x in pinned(pins, root/overlay.OUT/"EFFECTS.csv", EFFECTS) if x["group"] == "6"]
    check({(e["event"], e["request"], int(e["sample"])) for e in effects} ==
          {("ac1101_003", "947", 1246*1600), ("ac1101_005", "1040", 1611*1600)}
          and not {"947", "1040"} & {c["request"] for c in trace["cues"]}, "secondary sound scope")
    sources = trace["sources"]
    manifest, = [Path(s) for s in sources if s.endswith("family_editions_manifest.json")]
    meta = pinned(pins, manifest, sources[str(manifest)])
    base = manifest.parents[1]
    font, = [x for x in meta["source_snapshots"] if x["label"] == "audited subtitle font"]
    profile, = [x for x in meta["source_snapshots"] if "layout 416x232" in x["label"]]
    history.link(pins, Path(font["path"]), font["sha256"])
    style = pinned(pins, cap.TOOL/"subtitle_layout_profiles"/Path(profile["path"]).name, profile["sha256"])
    filters = {"none": "null"}
    grid = {}
    for lang in ("ja", "zh"):
        srt = meta["artifacts"]["subtitles_"+lang]
        path = base/srt["path"]
        check(history.link(pins, path, srt["sha256"]) == sources[str(path)], "subtitle drift")
        grid[lang] = [(x["start_ms"], x["end_ms"]) for x in cap.parse_srt(path)]
        filters[lang] = cap.subtitle_filter(style, srt_path=srt["path"],
                                           fonts_dir=Path(font["path"]).parent.as_posix().replace(":", "\\:"))
    check(grid["ja"] == grid["zh"] and len(grid["ja"]) == 31, "subtitle grid differs")
    aac = report["checks"]["none"]["aac_sha256"]
    check(cap.stream_sha(old, "a:0") == aac, "old audio changed")
    return trace, dict(old=old, base=base, filters=filters, grid=grid["ja"], aac=aac, effects=effects)


def host_slot(runtime, host, viewports):
    scene, = [s for s in runtime["scenes"] if s["name"] == host["scene"]]
    cut, = scene["cuts"]
    layer, order = next_slot(cut, host["host"]+".z2d")
    key = [layer["hash_low"], layer["hash_high"]]
    index, = [h["index"] for h in runtime["layers"] if [h["hash_low"], h["hash_high"]] == key]
    v = viewports[index]
    check(index in (5, 7, 8) and key == v["hash_words"] and v["index"] == index
          and v["render_buffer_target"] == 0 and v["stored_opacity"] == 1
          and v["stored_viewport_ltrb"] == [128, 0, 1152, 576], "unexpected viewport")
    return index, order


def next_slot(cut, filename):
    match, = [(layer, i) for layer in cut["nodes"] for i, n in enumerate(sec.nodes(layer["children"]))
              if n["type"] == 20 and n["name"] == filename]
    return match


def join_layer(x, z, host_start):
    n = int(x["element"], 16) & 0x07FFFFFF
    check(int(z["movie_layer_tag_value_hex"], 16) == 0x50000000+n and z["parent_z2d"] == x["host"]
          and z["authored_blend_enum"] == int(x["blend"]) and z["position"] == z["pivot"] == [512, 288]
          and [z["layer_width"], z["layer_height"]] == [1024, 576] and x["opacity"] == "1.0"
          and host_start+z["start_frame"] == int(x["first"])
          and host_start+z["end_frame_inclusive"]+1 == int(x["end"]), "layer mismatch "+x["source"])
    if x["status"] == "NO_TABLE_NAME":
        check(not x["identity"] and z["compiled_table_present"] is False and x["blend"] == "2"
              and "_add" in x["source"], "unresolved layer is not an unbound add slot")
        return None
    check(x["status"] == "STRUCTURAL_KEY" and x["blend"] == "0" and z["effective_renderer_state"] == 1
          and z["compiled_table_present"] is True, "not a state-1 picture")
    return n


def schedule(root, pins, trace):
    layers, hosts, events = sec.tables(root, pins, "LAYERS.csv", "HOSTS.csv", "EVENTS.csv")
    rel, digest = sec.CAPTURES[FAMILY]
    runtime = pinned(pins, root/rel, digest)["events"]
    gdp = pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"
                 /"GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", GDP)["project"]["layers"]
    z2d = pinned(pins, root/"ac1101_movie_layer_reachability_authority_v129r1_20260824"
                 /"AC1101_MOVIELAYER_REACHABILITY_AUTHORITY.json", AUTH)["z2d_chunks"]
    rows, absent = [], []
    for chapter in trace["chapters"]:
        k = chapter["event"]
        length = chapter["end_frame_exclusive"]-chapter["start_frame"]
        event, = [e for e in events if e["event"] == k]
        path, = [Path(s) for s in trace["sources"] if Path(s).parts[-2:] == ("events", k+".json")]
        edit = pinned(pins, path, trace["sources"][str(path)])
        selected = []
        for host in (h for h in hosts if h["event"] == k and int(h["layers"])):
            start = sec.verify_host(event, host, runtime[k])
            index, order = host_slot(runtime[k], host, gdp)
            chunk, = [z for z in z2d if z["name"] == host["host"]]
            header = chunk["header"]
            items = [x for x in layers if x["event"] == k and x["host"] == host["host"]]
            check([header["canvas_width"], header["canvas_height"], header["frame_rate"]] == [1024, 576, 30]
                  and header["scene_frame_count"] == int(host["frames"])
                  and len(items) == len(chunk["movie_layers"]) == int(host["layers"]), "host drift")
            for x in items:
                name = x["source"]
                z, = [a for a in chunk["movie_layers"] if a["z2d_reference"] == name+".dgm"]
                tag = join_layer(x, z, start)
                if tag is None:
                    absent.append(dict(event=k, host=host["host"], name=name, status="UNBOUND_NO_SUBSTITUTION"))
                    continue
                old, = [c for c in edit["clips"] if c["dgm_name"] == name]
                role = old["dgm_role"]
                a, b = int(x["first"]), int(x["end"])
                check(role in ("background", "screen_overlay") and 0 <= a < b <= length
                      and b-a <= int(x["source_frames"]), "unbound or clipped layer")
                selected.append(dict(event=k, name=name, identity=x["identity"], host=x["host"],
                    slot=index, order=order, tag=tag, first=a, end=b, global_first=chapter["start_frame"]+a,
                    global_end=chapter["start_frame"]+b, role=role, source_frames=int(x["source_frames"])))
        check(Counter(s["name"] for s in selected) == Counter(c["dgm_name"] for c in edit["clips"]),
              "not all old sources accounted for")
        rows.extend(sorted(selected, key=lambda s: (s["slot"], s["order"], -s["tag"])))
    check(len(rows) == 51 and len(absent) == 10 and len({s["identity"] for s in rows}) == 35,
          "schedule scope drift")
    return rows, absent


def source_over(dst, rgb, alpha):
    check(dst.shape == rgb.shape == (*alpha.shape, 3)
          and dst.dtype == rgb.dtype == alpha.dtype == np.uint8, "unaligned pictures")
    a = alpha[..., None].astype(np.uint16)
    return ((rgb*a + dst*(255-a) + 127)//255).astype(np.uint8)


def canvas(plane):
    if plane.shape[1:3] == (232, 416):
        return plane
    check(plane.shape[1:3] in ((120, 208), (144, 256)), "unexpected layer size")
    return np.stack([np.asarray(Image.fromarray(frame).resize((416, 232), Image.Resampling.BILINEAR))
                     for frame in plane])


def load_picture(row, ref, packages, bound):
    meta, rgb, a = overlay.decode_picture(ref, packages, bound)
    check(meta["identity"] == row["identity"] and meta["source"] == row["name"]
          and meta["frames"] == row["source_frames"], "slice assignment")
    if row["role"] == "background":
        check(meta["alpha_min"] == 255 and rgb.shape[1:3] == (232, 416), "not an opaque background")
    else:
        check(meta["alpha_min"] == 0 and meta["alpha_max"] > 0, "empty effect")
    return meta, rgb, a


def compose(out, rows, fetch, masks):
    covered = np.zeros(len(out), dtype=np.int16)
    # Prove the split between fully opaque base and overlay on this edit.
    blocks = [x for x in rows if x["role"] == "background"]
    check(blocks and rows[:len(blocks)] == blocks, "interleaved drawing order")
    for x in blocks:
        rgb, _ = fetch(x)
        a, b = x["first"], x["end"]
        out[a:b] = rgb[:b-a]
        covered[a:b] += 1
    stop = max(x["end"] for x in blocks)
    check(np.all(covered[:stop]) and stop <= len(out), "unbound picture before tail")
    out[stop:] = out[stop-1]
    for x in rows[len(blocks):]:
        rgb, alpha = fetch(x)
        a, b = x["first"], x["end"]
        top, weight = canvas(rgb[:b-a]), canvas(alpha[:b-a])
        if x["identity"] in ("patch:1717", "patch:1718"):
            masks[x["identity"]] = (x["global_first"], overlay.picture_mask(top, weight))
        if x["identity"] == "patch:1803":
            check(not top.any() and weight.max((1, 2)).tolist() == [i*153//15 for i in range(15)]+[153]*15
                  and weight[15:].min() == 153, "black fade mismatch")
        out[a:b] = source_over(out[a:b], top, weight)
    return dict(event=rows[0]["event"], hold=len(out)-stop, background_end=stop,
                prior_frames=len(out), overlapping_background=int((covered > 1).sum()),
                overlay_uses=len(rows)-len(blocks), rgb_sha256=sha(out))


def replay(root):
    pins = {}
    trace, ctx = prior(root, pins)
    rows, absent = schedule(root, pins, trace)
    files = pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", overlay.FILES)
    catalog = pinned(pins, root/"native416_static_source_universe_v219r5_20260824"
                     /"ALL_COMPILED_CRI_MEDIA_PROBES.csv", sec.census.CATALOG)
    bound = {x["identity"]: x for x in files}
    packages = overlay.containers(pins)
    left = Counter(x["name"] for x in rows)
    cache, masks, sources = {}, {}, []

    def fetch(x):
        name = x["name"]
        if name not in cache:
            ref, = [a for a in catalog if a["official_name"] == name]
            meta, rgb, alpha = load_picture(x, ref, packages, bound)
            sources.append(meta)
            cache[name] = (meta["identity"], rgb, alpha)
        identity, rgb, alpha = cache[name]
        check(identity == x["identity"] and len(rgb) == x["source_frames"], "conflicting picture")
        left[name] -= 1
        if not left[name]:
            del cache[name]
        return rgb, alpha

    film = np.empty((FRAMES, 232, 416, 3), np.uint8)
    chapters = []
    for t in trace["chapters"]:
        target = film[t["start_frame"]:t["end_frame_exclusive"]]
        chapters.append(compose(target, [x for x in rows if x["event"] == t["event"]], fetch, masks))
    check(not cache and not any(left.values()) and len(sources) == 35
          and len({x["raw_sha256"] for x in sources}) == 35 and sum(c["hold"] for c in chapters) == 482
          and sum(c["overlapping_background"] for c in chapters) == 108
          and sum(c["overlay_uses"] for c in chapters) == 17, "incomplete edit")
    proof = {"SOURCES.csv": history.csv_bytes(sources), "SCHEDULE.csv": history.csv_bytes(rows),
             "UNBOUND.csv": history.csv_bytes(absent), "CHAPTERS.csv": history.csv_bytes(chapters),
             "INPUTS.json": history.json_bytes(pins), "UNRESOLVED_SOUNDS.csv": history.csv_bytes(ctx["effects"])}
    return film, masks, proof, ctx


def path_at(folder, lang):
    return folder/("ac1101_v329_comparison__"+lang+".mp4")


def encode(folder, film, ctx):
    with ExitStack() as processes:
        streams = []
        for lang in LANG:
            cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n", "-f", "rawvideo",
                   "-pix_fmt", "rgb24", "-s:v", "416x232", "-r", "30", "-i", "pipe:0", "-i", ctx["old"],
                   "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
                   "-vf", ctx["filters"][lang], "-c:v", "libx264", "-preset", "slow", "-crf", "14",
                   "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", path_at(folder, lang)]
            streams.append(processes.enter_context(subprocess.Popen(cmd, cwd=ctx["base"], stdin=subprocess.PIPE)))
        for proc in streams:
            proc.stdin.write(memoryview(film).cast("B"))
            proc.stdin.close()
        for proc in streams:
            check(proc.wait() == 0, "encode failed")


def controls(film, masks, old, path):
    def gray(p):
        return np.frombuffer(overlay.media.decode(p), "u1").reshape(FRAMES, 232, 416)
    before = gray(old)
    after = gray(path)
    details = {}
    for code, (a, mask) in masks.items():
        b = a+len(mask)
        prev = overlay.compare_dark_pixels(before[a:b], mask)
        curr = overlay.compare_dark_pixels(after[a:b], mask)
        check(curr["mask_samples"] > 9000 and prev["bright_samples"] > 9000
              and curr["bright_samples"] == 0, "lost dark detail")
        details[code] = dict(first=a, end=b, before=prev, after=curr)
    check(len(details) == 2, "missing NEXT")
    fade = slice(1626, 1641)
    levels = [float(v[fade].mean()) for v in (before, after)]
    check(150 < levels[0] < 160 and 59 < levels[1] < 66, "wrong fade strength")
    # Compare all output pictures to the actual input, not just the two repair sites.
    error = []
    for i in range(0, FRAMES, 30):
        raw = film[i:i+30].astype(np.float32)
        expected = raw[..., 0]*.299 + raw[..., 1]*.587 + raw[..., 2]*.114
        error.extend(abs(expected-after[i:i+30]).mean((1, 2)).tolist())
    check(len(error) == FRAMES and max(error) < 6, f"decode drift: {max(error)}")
    return dict(next_prompt=details, fade_before_after=levels, max_luma_mae=max(error),
                frames_compared=len(error), mean_luma_mae=float(np.mean(error)))


def first_visible(ms):
    return (ms*30+999)//1000


def sampled(path, points):
    # Keep the select expression below ffmpeg's recursion limit.
    return np.concatenate([cap.frames(path, points[i:i+72]) for i in range(0, len(points), 72)])


def caption_controls(folder, grid):
    # Include overlapping captions. A positive sample in an overlap verifies
    # some visible text, not each line's legibility or dialogue timing.
    windows = [(first_visible(a), first_visible(b)) for a, b in grid]
    points = sorted({i for a, b in windows for i in (a-1, a, (a+b)//2, b-1, b) if 0 <= i < FRAMES})
    active = np.array([sum(a <= i < b for a, b in windows) for i in points])
    ref = sampled(path_at(folder, "none"), points)
    rows = []
    for lang in ("ja", "zh"):
        delta = abs(sampled(path_at(folder, lang), points)-ref)
        pixels = (delta[:, 154:] > 55).sum((1, 2))
        top = delta[:, :115].mean((1, 2))
        for i, a, count, diff in zip(points, active, pixels, top, strict=True):
            rows.append(dict(lang=lang, frame=i, active=int(a), lower_pixels=int(count), upper_mae=float(diff)))
        check(max(top) < 5, "image mismatch")
    return rows


def verify(folder, film, masks, proof, ctx):
    products = []
    for lang in LANG:
        path = path_at(folder, lang)
        probe = cap.probe_media(path)
        clock = cap.packets(path, FRAMES)
        check(probe["frame_count"] == FRAMES and (probe["width"], probe["height"]) == (416, 232)
              and probe["frame_rate"] == "30/1" and probe["audio_sample_rate"] == 48000
              and probe["audio_channels"] == 2 and probe["video_codec"] == "h264"
              and probe["audio_codec"] == "aac" and cap.clean(clock) and clock["end_error_samples"] == 0
              and cap.stream_sha(path, "a:0") == ctx["aac"], f"{lang} clock or audio drift")
        products.append(dict(edition=lang, path=path.name, sha256=file_sha256(path), **probe, clock=clock))
    check(len({x["sha256"] for x in products}) == 3, "duplicate edition")
    metrics = controls(film, masks, ctx["old"], path_at(folder, "none"))
    captions = caption_controls(folder, ctx["grid"])
    errors = [x for x in captions if (x["lower_pixels"] < 45 if x["active"] else x["lower_pixels"] >= 10)]
    check(not errors, f"caption check failed: {errors[:3]}")
    proof["CAPTIONS.csv"] = history.csv_bytes(captions)
    summary = dict(family=FAMILY, group=6, chapters=13, frames=FRAMES, sources=35, primary_uses=34,
                   overlay_uses=17, unbound_add_slots=10, held_base_frames=482, cues_per_language=31,
                   subtitle_controls=len(captions), multi_active_samples=sum(c["active"] > 1 for c in captions),
                   prior_aac_sha256=ctx["aac"], media=products, metrics=metrics,
                   grade="PRIVATE_COMPARISON_ONLY", review_additions=0, publishable=False,
                   human_approved=False, old_media_modified=False, runtime_exact=False,
                   pending=["event exits, repeats, base holds and draw overlap",
                            "947/1040 start/stop; existing v316 audio unchanged",
                            "unbound add layers, simultaneous captions, GPU color and sampling fidelity"],
                   transform="First authored movie pass; raw Y alpha, vflip once, bilinear on subcanvas planes, "
                             "state 1 over opaque base. v21 chapter grid with final base held, no overlay extension.")
    proof["SUMMARY.json"] = history.json_bytes(summary)
    totals = {k: sha(v) for k, v in proof.items()}
    totals.update({a["path"]: a["sha256"] for a in products})
    proof["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(totals.items())).encode()
    return metrics


def run(root, mode):
    folder = root/OUT
    check(mode in ("preflight", "build", "verify"), "unknown mode")
    check(mode != "build" or not folder.exists(), "refuse overwrite")
    check(mode != "verify" or folder.is_dir(), "missing comparison")
    film, masks, proof, ctx = replay(root)
    check(sha(film) == REPLAY_SHA, "reference replay changed")
    print("preflight", REPLAY_SHA, "31 cues, 13 chapters, 51 layer uses; unchanged AAC:", ctx["aac"], flush=True)
    if mode == "preflight":
        return
    if mode == "build":
        with TemporaryDirectory(dir=root, prefix=".ac1101_compare_") as tmp:
            stage = Path(tmp)/"verified"
            stage.mkdir()
            encode(stage, film, ctx)
            metrics = verify(stage, film, masks, proof, ctx)
            history.save(stage, proof)
            check(not folder.exists(), "output race")
            stage.rename(folder)
    else:
        metrics = verify(folder, film, masks, proof, ctx)
    check({p.name for p in folder.iterdir()} == set(proof) | {path_at(folder, k).name for k in LANG}
          and all((folder/k).read_bytes() == v for k, v in proof.items()), "receipt drift")
    print(metrics)
    print(folder, sha(proof["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("preflight", "build", "verify"), required=True)
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
