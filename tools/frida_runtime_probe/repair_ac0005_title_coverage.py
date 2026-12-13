"""Rebuild group 33 from native planes, check the two edits and refresh only its first-watch pointer."""
import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from . import audit_native416_challenge_projection as proj
from . import build_ac0005_title_audio_revision as se
from . import build_native416_first_watch_revision as watch
from . import repair_native416_patch_fidelity as fidelity
from .audit_final_media_history import check, file_sha256, sha


geo, history, cz = proj.geo, proj.history, proj.cz
silent, legacy = fidelity.silent, fidelity.legacy
V404 = "36FE013D07903DD7848EB1E781AB52DA766C77971501F993A3B1746CEEBA165E"
OUT = "native416_ac0005_full_source_v405_20261213"
PLAYLIST = "REVIEW_v405_25groups.m3u8"
TITLE = "调整屋会谈（标题透底与完整片尾）_ac0005"
NAME = TITLE + "__none.mp4"
# CRF 15, 13 and 12 collapsed distinct decoded frames in this source-only tail.
QUALITY = ["-c:v", "libx264", "-preset", "slow", "-crf", "11", "-pix_fmt", "yuv420p"]
W, H, Y = 416, 232, 416*232
RECT = (42, 23, 333, 186)
BASE, LABEL = "ac0005_001", "ac0005_001_title_logo"
SECOND = "ac0005_002"
N = 1780
CHAPTERS = [(0, 100, "标题入口差分"), (100, 1300, "无标题会谈"), (1300, N, "原片尾段（超出已证路线）")]


def queue_at_start(root, pins):
    summary, first, holds, delta = geo.readback(root, pins, watch.OUT, proj.dispatch.V401,
                                                ["SUMMARY.json", "FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv"])
    queue = [dict(x, group=int(x["group"])) for x in first]
    excluded = {x["sha256"] for x in holds} | {x["old_sha256"] for x in delta}
    original = root/watch.hub.HUB/watch.NAME
    history.link(pins, original, summary["sha256"])
    check(len(holds) == 30 and {int(x["group"]) for x in holds} == watch.HOLD and
          {int(x["group"]) for x in delta} == {18, 19, 20} and
          watch.validate(queue, excluded) == original.read_bytes(), "prior queue drift")
    for x in queue:
        history.link(pins, Path(x["review_file"]), x["sha256"])
    q, = [x for x in queue if x["group"] == 33]
    check(q["edition"] == "none" and q["family"] == "ac0005" and q["frame_count"] == "1300" and
          Path(q["review_file"]).samefile(q["source_file"]), "wrong predecessor")
    return queue, holds, delta, q


def layout(events, hosts, placements, raw, draw):
    check(raw["no_event_playback_requested"] is True and
          [(x["event"], x["routes"]) for x in events] == [(BASE, "0:0"), (SECOND, "1:0")] and
          not any(x[k] for x in events for k in ("control", "overlays", "secondary")), "unexpected routes")
    for x in events:
        e = x["event"]
        ev = raw["events"][e]
        node, = ev["layer_nodes"]
        order = [BASE+".z2d"] + ([LABEL+".z2d"] if e == BASE else [])
        check(int(ev["event_code"], 0) == int(x["code"], 0) and node["draw_vector_count"] == 0 and
              [(c["type"], c["name"]) for c in node["child_array_order"]] == [(20, item) for item in order] and
              draw["events"][e]["effective_draw_order"] == order, "unresolved layer order")
    expected = [(BASE, BASE), (BASE, LABEL), (SECOND, BASE)]
    check([(x["event"], x["host"]) for x in hosts] == expected ==
          [(x["event"], x["host"]) for x in placements], "host identity")
    for x, p in zip(hosts, placements, strict=True):
        title = x["host"] == LABEL
        n = 100 if title else 1680
        check(x["cut_frames"] == "1200" and x["start"] == x["cut_offset"] == x["calls"] == x["loop"] == "0"
              and x["role"] == "primary" and int(x["frames"]) == n and
              json.loads(x["fields"]) == [0, n-1]*3+[-1] and json.loads(x["flags"]) == [0, 2, int(not title)],
              "unresolved scene clock")
        check(p["identity"] == ("main:13" if title else "main:12") and int(p["order"]) == int(title) and
              p["renderer_state"] == "1" and p["opacity"] == "1.0" and
              p["element"] == ("0x70000004" if title else "0x70000000") and
              tuple(json.loads(p["native_xywh"])) == (RECT if title else (0, 0, W, H)), "projection drift")


def inputs(root, pins, q):
    def bound(ref):
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])

    parent = geo.pinned(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    plan = bound(parent["plan"])
    p, build = se.preflight(plan)
    for key, ref in plan["inputs"].items():
        pins[str(p[key])] = ref["sha256"]
    authority, draw = map(bound, history.read(p["visual_plan"])["authority"])
    check(authority["summary"]["language_specific_subtitle_cues"] == 0 and
          authority["summary"]["retained_voice_occurrences"] == 0, "unexpected dialogue")
    events, hosts = geo.readback(root, pins, proj.sc.OUT, cz.V320, ["EVENTS.csv", "HOSTS.csv"])
    slots, = geo.readback(root, pins, proj.OUT, V404, ["PROJECTIONS.csv"])
    layout([x for x in events if x["family"] == "ac0005"], [x for x in hosts if x["family"] == "ac0005"],
           [x for x in slots if x["event"].startswith("ac0005_")], bound(draw["runtime_input"]), draw)
    misses, = geo.readback(root, pins, proj.dispatch.OUT, proj.V403, ["FIRST_WATCH.csv"])
    missing = [x for x in misses if x["group"] == "33"]
    check(len(missing) == 5 and all(x["host"] == LABEL and x["substitute"] == "False" and
          x["runtime_remap"] == "UNOBSERVED" and x["default_no_primitive"] == "True" for x in missing),
          "unresolved movie replacement")
    contract, = geo.readback(root, pins, geo.duo.abi.OUT, geo.duo.ABI_SUMS, ["CONTRACT.json"])
    check(contract["game"] == pins[str(p["binary"])] and
          contract["planar_alpha"] == "raw_y_byte_to_rgba_offset_3_null_lut" and
          contract["blend"]["gl_blend_func_separate"] == [770, 771, 1, 771] and
          all(contract["conversion"][k+"_stream"] == "apply_vflip_exactly_once_before_alphamerge"
              for k in ("color", "alpha")), "alpha contract")
    refs = geo.pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", proj.sc.BINDINGS)
    sources = [x for x in refs if x["owner"] == "ac0005"]
    check([(x["identity"], x["name"], int(x["frames"])) for x in sources] ==
          [("main:12", BASE, 1680), ("main:13", "ac0005_title_logo", 100)], "changed source set")
    return p["se"], sources, dict(game_build=build, sound=2300, request=679, bus="SE",
                                  game=contract["game"], se_sha256=pins[str(p["se"])],
                                  default_inactive=[x["authored"] for x in missing],
                                  runtime_remap="UNOBSERVED", runtime_playback_verified=False)


def decode(raw, n):
    streams, voice = cz.old.elementary(raw, n)
    check(not voice and set(streams) == {b"@SFV", b"@ALP"}, "unexpected embedded track")

    def channel(key):
        pixels = subprocess.check_output([*cz.old.FF, "-xerror", "-f", "mpegvideo", "-i", "pipe:0",
                                          "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"],
                                         input=streams[key], timeout=60)
        return legacy.flip(np.frombuffer(pixels, np.uint8).reshape(n, Y*3//2), W, H)

    return channel(b"@SFV"), channel(b"@ALP")[:, :Y].reshape(n, H, W)


def convert(a, src, dst, shape):
    buf = subprocess.check_output([*cz.old.FF, "-xerror", "-f", "rawvideo", "-pix_fmt", src, "-s", "416x232",
                                   "-i", "pipe:0", "-pix_fmt", dst, "-f", "rawvideo", "-"],
                                  input=a.tobytes(), timeout=45)
    return np.frombuffer(buf, np.uint8).reshape(len(a), *shape)


def scale(a):
    return np.stack([np.asarray(Image.fromarray(v).resize(RECT[2:], Image.Resampling.BILINEAR)) for v in a])


def region(a):
    x, y, w, h = RECT
    return a[:, y:y+h, x:x+w]


def composite(base, logo, raw_alpha):
    check(len(base) == len(logo) == len(raw_alpha) == 100, "title length")
    dst, src = (convert(a, "yuv420p", "rgb24", (H, W, 3)) for a in (base, logo))
    rgb, weight = scale(src), scale(raw_alpha)
    check(np.all(weight.min((1, 2)) == 0) and np.all(weight.max((1, 2)) >= 254), "empty or solid title")
    out = dst.copy()
    region(out)[:] = geo.duo.source_over(region(dst), rgb, weight)
    check(np.all((out != dst).any((1, 2, 3))), "redundant title frame")
    yuv = convert(out, "rgb24", "yuv420p", (Y*3//2,))
    # Keep source bytes outside touched luma/chroma samples, including fully clear pixels.
    active = np.zeros((len(base), H, W), bool)
    region(active)[:] = weight > 0
    chroma = active.reshape(len(base), H//2, 2, W//2, 2).any((2, 4)).reshape(len(base), -1)
    changed = np.concatenate([active.reshape(len(base), -1), chroma, chroma], axis=1)
    return np.where(changed, yuv, base), weight


def diagnostics(frame, reference, mask):
    def luma(a):
        return region(a[:, :Y].reshape(-1, H, W)).astype(np.int16)

    err = np.abs(luma(frame)-luma(reference))
    zones = {"clear": mask <= 1, "opaque": mask >= 254, "partial": (mask > 80) & (mask < 160)}
    check(all(z.any() for z in zones.values()), "missing alpha control")
    return {k: dict(samples=int(z.sum()), mae=round(float(err[z].mean()), 6)) for k, z in zones.items()}


def assemble(pins, refs, old):
    archive, offsets = silent.archive(pins, "main")
    with archive.open("rb") as fh:
        main, full = decode(silent.raw(fh, offsets, "main", refs[0]), 1680)
        check(full.min() == 255, "transparent background")
        del full
        logo, alpha = decode(silent.raw(fh, offsets, "main", refs[1]), 100)
    title, mask = composite(main[:100], logo, alpha)
    hashes = [sha(row) for a in (title, main) for row in a]
    check(len(hashes) == len(set(hashes)) == N, "duplicate canonical frames")
    original = legacy.decode(old, 1300)
    prior = diagnostics(original[:100], title, mask)
    baseline = fidelity.compare(main[:1200], original[100:])
    check(prior["clear"]["mae"] > 100 and baseline["peak"] < 2 and not baseline["ambiguous"],
          "unexpected old title or old timeline")
    print("source", len(hashes), "prior", prior, baseline, flush=True)
    return title, main, mask, dict(old_title=prior, old_plain=baseline, unique_native_edit_frames=len(hashes),
                                   picture_digest=sha("".join(hashes).encode("ascii")), source_path=str(archive),
                                   omitted_tail_frames=480, new_tail_equals_prior_source_frames=0)


def encode(target, title, main, sound):
    meta = target.parent.parent/"title.ffmeta"
    check(not target.exists() and not meta.exists(), "already encoded")
    with meta.open("x", encoding="utf8", newline="\n") as f:
        f.write(";FFMETADATA1\n")
        for a, b, label in CHAPTERS:
            f.write(f"[CHAPTER]\nTIMEBASE=1/30\nSTART={a}\nEND={b}\ntitle={label}\n")
    cmd = [*cz.old.FF, "-xerror", "-n", "-f", "rawvideo", "-pixel_format", "yuv420p", "-video_size", "416x232",
           "-framerate", "30", "-i", "pipe:0", "-i", str(sound), "-f", "ffmetadata", "-i", str(meta),
           "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "2", "-map_chapters", "2",
           "-fps_mode", "passthrough", *QUALITY, "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "160k",
           "-af", f"apad=whole_len={N*1600},atrim=end_sample={N*1600}",
           "-movie_timescale", "48000", "-video_track_timescale", "15360", "-movflags", "+faststart", str(target)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        try:
            for data in (title, main):
                proc.stdin.write(memoryview(data).cast("B"))
            proc.stdin.close()
            check(proc.wait(timeout=180) == 0, "ffmpeg failed")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=30)


def verify_chapters(chapters):
    check(len(chapters) == len(CHAPTERS), "chapter count")
    for c, (a, b, label) in zip(chapters, CHAPTERS, strict=True):
        check(c["tags"]["title"] == label and abs(float(c["start_time"])-a/30) < .001 and
              abs(float(c["end_time"])-b/30) < .001, "chapter label or time")


def verify_quality(zones, sections, unique):
    check(len(sections) == 3 and all(x["peak"] < 3 and x["yuv_mean"] < 2 and x["ambiguous"] == 0
                                    and x["max_collapsed_step"] < .5 for x in sections),
          "picture drift or displaced frames")
    check(all(zones[k]["mae"] < 3 for k in ("clear", "partial", "opaque")), "title mask drift")
    check(unique == N, "repeated decoded frames")


def check_sound(ref, decoded):
    check(N*1600 <= len(decoded) < N*1600+1024 and np.isfinite(decoded).all(), "bad audio duration")
    metrics = se.check_audio(ref, decoded[:se.SAMPLES])
    metrics["trailing_peak"] = float(np.abs(decoded[se.SE_SAMPLES+2048:]).max())
    check(metrics["trailing_peak"] < .0001, "sound after SE")
    return metrics


def inspect_result(target, title, main, weight, sound, proof):
    report = legacy.dual.probe(target, N)
    chapters = se.chapters(target)
    verify_chapters(chapters)
    mix = check_sound(se.audio(sound), se.audio(target))
    result = legacy.decode(target, N)
    sections = []
    for (a, b, label), ref in zip(CHAPTERS, (title, main[:1200], main[1200:]), strict=True):
        section = result[a:b]
        sections.append(dict(first=a, end=b, title=label, original_yuv=sha(ref), result_yuv=sha(section),
                             **fidelity.compare(ref, section)))
    unique = len({sha(row) for row in result})
    zones = diagnostics(result[:100], title, weight)
    print("verification", mix, zones, unique, [dict(peak=x["peak"], ambiguous=x["ambiguous"],
          collapsed=x["collapsed"], mean=x["yuv_mean"]) for x in sections], flush=True)
    verify_quality(zones, sections, unique)
    proof.update(audio=mix, title=zones, chapters=chapters, sections=sections, unique_decoded_frames=unique,
                 qa="PASSED", probe=report)
    return report


def revise(queue, holds, delta, path, proof_path, proof_sha, report):
    q, = [x for x in queue if x["group"] == 33]
    check(q["family"] == "ac0005" and q["edition"] == "none" and q["frame_count"] == "1300" and
          q["audio_profile"] == "no_bgm" and q["automatic_qa"] == "PASSED" and
          q["human_status"] == "HUMAN_PLAYBACK_REQUIRED" and
          q["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES", "not a pending predecessor")
    replaced = dict(q, title=TITLE, review_group_id="ac0005_native416_v405", frame_count=str(N),
                    duration_seconds=f"{N/30:.6f}", review_file=str(path), source_file=str(path), link_mode="index_only",
                    samefile="True", sha256=report["sha256"], probe_sha256=report["media"]["probe_sha256"],
                    evidence_path=str(proof_path), evidence_sha256=proof_sha)
    excluded = {x["sha256"] for x in holds} | {x["old_sha256"] for x in delta} | {q["sha256"]}
    new = [replaced if x["group"] == 33 else x for x in queue]
    check(len(new) == len({x["sha256"] for x in new}) == len({x["review_file"] for x in new}) == 25 and
          [x["group"] for x in new] == sorted(set(range(1, 36))-watch.HOLD) and
          sum(int(x["frame_count"]) for x in new) == 74896 and
          not any(x["sha256"] in excluded or watch.gate.history_hold(x["sha256"]) for x in new),
          "invalid playlist revision")
    revision = dict(group=33, family=q["family"], old_path=q["review_file"], old_sha256=q["sha256"],
                    replacement=str(path), sha256=report["sha256"], frame_delta=480, reason="ALPHA_AND_SOURCE_TAIL",
                    approval=False, publish=False)
    return new, delta+[revision], watch.hub.playlist(new)


def build(root, folder, create):
    pins = {}
    queue, holds, delta, q = queue_at_start(root, pins)
    sound, refs, context = inputs(root, pins, q)
    old = Path(q["review_file"])
    title, main, mask, baseline = assemble(pins, refs, old)
    check(len(se.audio(sound)) == se.SE_SAMPLES, "SE length")
    if folder is None:
        return
    dest = root/OUT
    target = folder/NAME
    if create:
        encode(target, title, main, sound)
    check(target.is_file() and not target.is_symlink() and target.resolve().parent == folder.resolve()
          and 0 < target.stat().st_size < 2*sum(int(x["size"]) for x in refs), "wrong target or excess bitrate")
    proof = dict(schema="native416_ac0005_alpha_coverage_v405", family="ac0005", strict_no_bgm=True,
                 old_path=str(old), old_sha256=q["sha256"], sources=refs, context=context, baseline=baseline,
                 native_single_session_claimed=False, gpu_bit_exact=False, label_xywh=RECT, alpha="raw_Y_source_over",
                 script_lf_sha256=sha(Path(__file__).read_bytes().replace(b"\r\n", b"\n")),
                 encoding=QUALITY, scaling="BILINEAR",
                 encoder=subprocess.check_output(["ffmpeg", "-version"]).decode("utf8").splitlines()[0],
                 blocked_p16_p17_p18_leak_count=0, child_local_only_timing_leak_count=0,
                 source_media_modified=False, bilibili_uploaded=False)
    report = inspect_result(target, title, main, mask, sound, proof)
    media = dict(path=str(dest/NAME), sha256=report["sha256"], bytes=target.stat().st_size, **report["media"],
                 edition="none", audio_profile="no_bgm", human_status=q["human_status"],
                 publish_status=q["publish_status"], automatic_qa="PASSED")
    proof.update(media=[media], status="HUMAN_PLAYBACK_REQUIRED")
    receipt = "PRODUCTION_VERIFICATION.json"
    blob = history.json_bytes(proof)
    new, changes, data = revise(queue, holds, delta, dest/NAME, dest/receipt, sha(blob), report)
    summary = dict(playlist=str(root/watch.hub.HUB/PLAYLIST), sha256=sha(data), review_groups=len(new),
                   previous_sha256=pins[str(root/watch.hub.HUB/watch.NAME)], held_groups=sorted(watch.HOLD),
                   previous=str(root/watch.hub.HUB/watch.NAME), changes_from_v401=[33], retained=24,
                   changes_from_v23=[18, 19, 20, 33], total_frames=74896, duration_seconds=74896/30,
                   files_added=1, redundant_copies=0, media=media, approved=False, upload=False)
    out = legacy.br.speech.previous.policy.outputs(summary, pins, FIRST_WATCH=new, HOLDS=holds, REVISIONS=changes)
    out[receipt] = blob
    hashes = {k: sha(v) for k, v in out.items() if k != "SHA256SUMS.txt"}
    hashes[NAME] = report["sha256"]
    out["SHA256SUMS.txt"] = "".join(f"{h}  {k}\n" for k, h in sorted(hashes.items())).encode("utf8")
    if create:
        history.save(folder, out)
    check(all((folder/k).read_bytes() == v for k, v in out.items()) and
          set(x.name for x in folder.iterdir()) == set(hashes) | {"SHA256SUMS.txt"} and
          all(file_sha256(folder/k) == v for k, v in hashes.items()), "delivery changed")
    print("media", report["sha256"], "playlist", sha(data), "sums", sha(out["SHA256SUMS.txt"]), flush=True)
    return data, new


def run(root, mode):
    dest = root/OUT
    hub = root/watch.hub.HUB
    check((hub/"CURRENT_REVIEW").resolve(strict=True) == (hub/"releases"/watch.hub.RELEASE).resolve(strict=True)
          and hub.resolve(strict=True).parent == root, "unexpected release")
    if mode == "preflight":
        return build(root, None, False)
    path = hub/PLAYLIST
    check(mode in ("save", "verify"), "mode")
    if mode == "save" and not dest.exists():
        check(not path.exists(), "playlist collision")
        with TemporaryDirectory(dir=root, prefix="ac0005_alpha_") as tmp:
            stage = Path(tmp)/OUT
            stage.mkdir()
            data, queue = build(root, stage, True)
            check(not dest.exists(), "publication race")
            stage.rename(dest)
    else:
        check(dest.resolve(strict=True).parent == root and not dest.is_symlink(), "external version")
        data, queue = build(root, dest, False)
    check(all(file_sha256(Path(x["review_file"])) == x["sha256"] for x in queue), "post-publish digest drift")
    if mode == "save":
        watch.publish(path, data)
    check(not path.is_symlink() and path.read_bytes() == data, "unverified playlist")
    print(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
