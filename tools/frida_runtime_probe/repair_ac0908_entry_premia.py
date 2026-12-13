"""Revise only the two inherited ac0908 video ranges. Keep v291 AAC, chapter boundaries and other GOPs."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_entry_effects as trace
from . import repair_native416_presentation_grid as grid
from .audit_final_media_history import check, file_sha256, sha

rev, history, geo = trace.rev, trace.history, trace.geo
watch, legacy, cz = rev.watch, rev.legacy, rev.cz
OUT = "native416_ac0908_entry_premia_v407_20261213"
V406 = "6524322A96D241136389C8ADE7A824A7A89BDCAF5AE315EDB31863EB451A672E"
NAME = "REVIEW_v407_25groups.m3u8"
TITLE = "万万岁六种菜品（入口与特别套餐修订）_ac0908"
LANG = ("none", "ja", "zh")
FILES = {k: TITLE+"__"+k+".mp4" for k in LANG}
SPAN = ((0, 165), (165, 3237), (3237, 3421), (3421, 3915))
CODEC = "SHA256:e8f2218a9e5400a51668aebe8a1d21a445c6dea56f9faf20c1d7b64d0db3d42e"
TEXT = {"ja": "由比鶴乃：万々歳スペシャルセットだよ！", "zh": "由比鹤乃：万万岁特制套餐来啦！"}
GLYPH = "6BC4437F77B26127E1487FFD2B2837F52081FC21E8CF0EBD0DC0D24D03BDFD85"
SCENE = "AE79E7506486BAD58485FCA58E3FCEE6E64063C7292E1706732FACF9725BC087"
FF = [*cz.old.FF, "-xerror", "-n"]
# Keep the same parameter sets as the two unmodified H.264 ranges.
ENCODE = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-x264-params", "zones=0,999,b=2.5",
          "-pix_fmt", "yuv420p", "-movie_timescale", "15360", "-video_track_timescale", "15360"]


def dialogue(food, prior, pins):
    def bound(path, digest):
        return geo.pinned(pins, Path(path), digest)

    comp = bound(prior["authority_inputs"]["event_composition"], trace.voice.PINS["composition"][1])
    glyphs = bound(comp["inputs"]["glyph_authority"], GLYPH)
    jp = glyphs["z2d"]["display_text_from_exact_sprite_x_order"]
    check(jp == TEXT["ja"].split("：")[1] and glyphs["assertions"]["display_text_matches_catalog"] and
          glyphs["assertions"]["all_sprite_layers_active_frames_0_to_29"], "unproven JA line")
    voice, = [x for x in food["mix"]["cues"] if x.get("request_id") == 3511]
    check(voice["chapter"] == 13 and voice["sound_id"] == 16784 and voice["bus"] == "VOICE" and
          voice["source"]["sha256"] == trace.voice.VOICE_SHA and voice["source"]["code"] ==
          "16784_tur_万々歳_万々歳スペシャルセットだよ", "dialogue ownership")
    start = voice["destination_sample"]
    end = start+voice["samples"]
    check((start, end) == (3243*1600, 3243*1600+93865), "voice clock")
    scene = bound(prior["authority_inputs"]["scene"], SCENE)
    first, = [x for x in scene["event_audio"] if x["event"] == "ac0908_001"]
    check([(x["leaf_request_id"], x["leaf_sound_code"], x["role"], x["start_ms"], x["end_ms"])
           for x in first["components"]] == [(765, 2650, "SE", 0, 5500)], "entry hold length")
    return dict(ja=TEXT["ja"], zh=TEXT["zh"], request=3511, start_sample=start, end_sample=end,
                first_frame=start//1600, end_frame_exclusive=(end+1599)//1600, game_caption=[3243, 3273],
                source_text=jp, translation_approved=False, caption_scope="dialogue, not native glyph dwell")


def parts(root, pins, sources):
    packs = geo.duo.overlay.containers(pins)
    records = {x["identity"]: x for x in sources}
    def get(identity):
        row = records[identity]
        color, alpha, pairs, info = trace.planes(packs, row, row["sha256"])
        check(info["sha_pairs"] == row["sha_pairs"] and len(set(pairs)) == int(row["frames"]), "planes changed")
        if identity.startswith("main:"):
            check(info["alpha_min"] == 255 and (info["width"], info["height"]) == (416, 232), "opaque base")
            return color
        check((info["width"], info["height"]) == (256, 144) and info["alpha_min"] == 0, "effect size")
        return color, alpha.reshape(-1, 144, 256)

    contract, = geo.readback(root, pins, geo.duo.abi.OUT, geo.duo.ABI_SUMS, ["CONTRACT.json"])
    check(contract["planar_alpha"] == "raw_y_byte_to_rgba_offset_3_null_lut" and
          contract["blend"]["gl_blend_func_separate"] == [770, 771, 1, 771], "blend changed")
    entry = np.concatenate([get("main:1286"), get("main:1287")])
    bg = np.concatenate([get("main:1301"), get("main:1302")])
    front, loop = get("patch:1805"), get("patch:1806")
    label = np.concatenate([front[0], loop[0][:120]])
    alpha = np.concatenate([front[1], loop[1][:120]])
    check(len(entry) == 87 and len(bg) == len(label) == len(alpha) == 180, "source span")
    base = rev.convert(bg, "yuv420p", "rgb24", (232, 416, 3))
    fx = color_fx(label)
    comp = geo.duo.source_over(base, geo.duo.canvas(fx), geo.duo.canvas(alpha))
    result = rev.convert(comp, "rgb24", "yuv420p", (rev.Y*3//2,))
    check(len({sha(x) for x in entry}) == 87 and len({sha(x) for x in result}) == 180, "repeated source")
    # Retain the v291 SE envelope, not a claim about repetition in play.
    return np.concatenate([entry, np.repeat(entry[-1:], 78, axis=0)]), result


def color_fx(data):
    rgb = subprocess.check_output([*FF, "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", "256x144", "-i", "pipe:0",
                                   "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], input=data.tobytes(), timeout=30)
    return np.frombuffer(rgb, np.uint8).reshape(180, 144, 256, 3)


def subtitle(base, lang, meta, pins, tmp):
    if lang == "none":
        return base
    font, = [Path(k) for k in meta if k.endswith("NotoSansSC-VF.ttf")]
    style, = [Path(k) for k in meta if k.endswith("project_approved_zh_video_subtitle_layout_416x232_v1.json")]
    history.link(pins, font, meta[str(font)])
    layout = geo.pinned(pins, style, meta[str(style)])
    path = tmp/(lang+".srt")
    grid.cap.assert_srt_round_trip(path, [dict(start_ms=200, end_ms=2156, text=TEXT[lang])])
    vf = grid.cap.subtitle_filter(layout, srt_path=path.name, fonts_dir=font.parent.as_posix().replace(":", "\\:"))
    vf = "settb=1/30000,setpts=N*1000+1,"+vf+",settb=1/30,setpts=N"
    b = subprocess.check_output([*FF, "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", "416x232", "-framerate", "30",
                                 "-i", "pipe:0", "-vf", vf, "-fps_mode", "passthrough", "-pix_fmt", "yuv420p",
                                 "-f", "rawvideo", "-"], input=base.tobytes(), cwd=tmp, timeout=35)
    out = np.frombuffer(b, np.uint8).reshape(base.shape)
    diff = out != base
    check(np.flatnonzero(diff.any(1)).tolist() == list(range(6, 65)) and not diff[:, :416*140].any(),
          "subtitle placement or adjacent frame changed")
    return out


def packets(path):
    entries = "stream=extradata_hash,nb_frames,start_pts,time_base:packet=pts,dts,duration,flags,data_hash"
    doc = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-of", "json", "-select_streams", "v:0",
        "-show_entries", entries, "-show_data_hash", "sha256", path], timeout=25))
    stream, = doc["streams"]
    pkts = doc["packets"]
    check(stream["extradata_hash"] == CODEC and stream["time_base"] == "1/15360" and stream["start_pts"] == 0
          and int(stream["nb_frames"]) == len(pkts), "H.264 header or start changed")
    return pkts


def check_packets(seq):
    check(len(seq) == 3915, "whole frame count")
    for a, b in SPAN:
        check("K" in seq[a]["flags"] and seq[a]["pts"] == a*512 and
              sorted(x["pts"] for x in seq[a:b]) == [i*512 for i in range(a, b)], "unsafe cut")


def untouched(before, after):
    check_packets(before)
    check_packets(after)
    for a, b in SPAN[1::2]:
        check(before[a:b] == after[a:b], "unrelated packets changed")
    return sum(b-a for a, b in SPAN[1::2])


def preflight(root, pins):
    food, cat = trace.load_queue(root, pins)
    summary, sources, old_files = geo.readback(root, pins, trace.OUT, V406,
                                               ["SUMMARY.json", "SOURCES.csv", "RESTAURANT.csv"])
    check(summary["lost_composite_positions"] == 3 and food["event_container_count"] == 17 and
          food["unique_complete_presentation_count"] == len(food["chapters"]) == 14 and
          len({x["aac"] for x in old_files}) == 1, "different delivery")
    def link(ref):
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])

    prior = link(food["source_evidence"])
    trace.voice.contract(prior, food)
    line = dialogue(food, link(prior["source_evidence"]), pins)
    files = {x["edition"]: x for x in old_files}
    for x in food["media"]:
        row = files[x["edition"]]
        check(x["path"] == row["path"] and x["sha256"] == row["sha256"] and
              food["checks"][x["edition"]]["aac_sha256"] == row["aac"], "prior movie changed")
        check_packets(packets(x["path"]))
    entry, result = parts(root, pins, sources)
    return files, line, cat["source_inputs"], entry, result, food["chapters"]


def encode_block(folder, key, yuv):
    output = folder/key
    subprocess.run([*FF, "-f", "rawvideo", "-s", "416x232", "-pix_fmt", "yuv420p", "-framerate", "30",
                    "-i", "pipe:0", "-vf", "setsar=1", "-fps_mode", "passthrough", *ENCODE, output],
                   input=yuv.tobytes(), check=True, timeout=75)
    check(len(packets(output)) == len(yuv), "block clock")


def join(tmp, target, original, block):
    subprocess.run([*FF, "-i", original, "-map", "0:v:0", "-c:v", "copy", "-an", "-map_metadata", "-1",
                    "-map_chapters", "-1", "-f", "segment", "-segment_frames", "165,3237,3421",
                    "-reset_timestamps", "1", "-segment_format", "mp4",
                    "-segment_format_options", "movie_timescale=15360:video_track_timescale=15360", tmp/"v%d.mp4"],
                   check=True, timeout=60)
    encode_block(tmp, "k2.mp4", block)
    listing = tmp/"cuts.ffconcat"
    with listing.open("x", encoding="ascii", newline="\n") as fp:
        fp.write("ffconcat version 1.0\n")
        for (a, b), name in zip(SPAN, ("k0.mp4", "v1.mp4", "k2.mp4", "v3.mp4"), strict=True):
            fp.write(f"file {name}\nduration {(b-a)/30:.6f}\n")
    subprocess.run([*FF, "-f", "concat", "-safe", "1", "-auto_convert", "0", "-i", listing, "-i", original,
                    "-map", "0:v", "-map", "1:a:0", "-map_chapters", "1", "-map_metadata", "1", "-c", "copy",
                    "-movie_timescale", "48000", "-video_track_timescale", "15360", "-movflags", "+faststart",
                    target], check=True, timeout=65)


def chapter_check(old, new, plan):
    check(len(new) == len(old) == len(plan) == 14, "chapter count")
    for a, b, segment in zip(old, new, plan, strict=True):
        check(a["tags"]["title"] == b["tags"]["title"] and
              all(a[t] == b[t] and abs(float(b[t])-segment[k]/30) < .001
                  for t, k in [("start_time", "start_frame"), ("end_time", "end_frame_exclusive")]),
              "chapter or time drift")


def check_caption(yuv, clean, target, lang):
    n = rev.Y
    mask = np.abs(target[:, :n].astype(np.int16)-clean[:, :n]) >= 60
    active = np.flatnonzero(mask.any(1)).tolist()
    check(active == ([] if lang == "none" else list(range(6, 65))), "caption frame span")
    delta = np.abs(yuv[:, :n].astype(np.int16)-clean[:, :n])
    signal = (delta >= 60).sum(1)
    check(np.flatnonzero(signal >= 80).tolist() == active, "visible caption leakage or absence")
    glyph = np.abs(yuv[:, :n].astype(np.int16)-target[:, :n])
    error = float(glyph[mask].mean()) if active else 0.
    # The original game's middle-of-screen caption must not also be baked under our line.
    bounds = delta.reshape(-1, 232, 416)[:, 106:125, 113:295]
    peak = float(bounds.mean((1, 2)).max())
    check(peak < 4 and error < 6, "old sprite or wrong text")
    return dict(active=len(active), start=3243 if active else None, end=3302 if active else None,
                glyph_mae=round(error, 6), central_peak=round(peak, 6),
                min_pixels=int(signal[active].min()) if active else 0)


def quality(original, new, entry, clean, label, lang):
    unedited = {}
    for a, b in SPAN[1::2]:
        check(np.array_equal(original[a:b], new[a:b]), "untouched range not bit exact")
        unedited[str(a)] = sha(new[a:b])
    checks = {}
    for name, start, n, reference in [("entry", 0, 87, entry[:87]), ("premia", 3237, 180, label),
                                      ("bridge", 3417, 4, original[3417:3421])]:
        dst = new[start:start+n]
        score = rev.fidelity.compare(reference, dst)
        check(score["peak"] < 1 and not score["ambiguous"] and len({sha(x) for x in dst}) == n,
              "frame ordinal drift or collapse: "+name)
        checks[name] = dict(**score, target=sha(reference), decoded=sha(dst))
    hold = rev.fidelity.compare(entry[87:], new[87:165])
    check(hold["peak"] < 1, "SE envelope drift")
    checks.update(hold=hold, outside_yuv=unedited, caption=check_caption(new[3237:3417], clean, label, lang))
    return checks


def one(tmp, dest, create, row, entry, clean, label, chapters):
    lang = row["edition"]
    src, target = Path(row["path"]), dest/FILES[lang]
    original = legacy.decode(src, 3915)
    if create:
        (tmp/"k0.mp4").hardlink_to(tmp.parent/"k0.mp4")
        join(tmp, target, src, np.concatenate([label, original[3417:3421]]))
    check(target.is_file() and not target.is_symlink() and target.resolve().parent == dest.resolve(),
          "media target drift")
    n = untouched(packets(src), packets(target))
    report = legacy.dual.probe(target, 3915)
    chapter_check(rev.se.chapters(src), rev.se.chapters(target), chapters)
    check(report["aac"] == row["aac"] and report["pts"]["pts_sha256"] == row["pts"] and
          report["sha256"] != row["sha256"] and target.stat().st_size < src.stat().st_size*1.20,
          "old picture, size, audio or packet clock drift")
    data = quality(original, legacy.decode(target, 3915), entry, clean, label, lang)
    data.update(old_sha256=row["sha256"], path_before=str(src), untouched_packets=n, aac=report["aac"],
                audio=report["audio"], pts=report["pts"], chapters=14, width=416, height=232)
    print(lang, n, data["caption"], data["entry"]["peak"], data["premia"]["peak"], flush=True)
    return dict(edition=lang, sha256=report["sha256"], bytes=target.stat().st_size, **report["media"],
                human_status="HUMAN_PLAYBACK_REQUIRED", automatic_qa="PASSED", audio_profile="no_bgm",
                publish_status="DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES"), data


def refresh(root, pins, proof, item):
    folder = root/rev.OUT
    refs = {line[66:]: line[:64] for line in (folder/"SHA256SUMS.txt").read_text(encoding="utf8").splitlines()}
    first, held, changes, previous = [geo.pinned(pins, folder/k, refs[k])
                                    for k in ("FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv", "SUMMARY.json")]
    queue = [dict(x, group=int(x["group"])) for x in first]
    old = root/watch.hub.HUB/rev.PLAYLIST
    history.link(pins, old, previous["sha256"])
    check(watch.hub.playlist(queue) == old.read_bytes() and {int(x["group"]) for x in held} == watch.HOLD and
          len(held) == 30 and [int(x["group"]) for x in changes] == [18, 19, 20, 33], "previous queue")
    q = queue[0]
    check(q["group"] == 4 and q["family"] == "ac0908" and q["edition"] == item["edition"] == "zh" and
          item["human_status"] == q["human_status"] == "HUMAN_PLAYBACK_REQUIRED" and
          item["publish_status"] == q["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES" and
          q["frame_count"] == "3915", "wrong revision scope")
    queue[0] = dict(q, title=TITLE, review_group_id="ac0908_native416_v407", review_file=item["path"],
                    source_file=item["path"], link_mode="index_only", samefile="True", sha256=item["sha256"],
                    evidence_path=str(root/OUT/"PRODUCTION_VERIFICATION.json"), evidence_sha256=sha(proof),
                    probe_sha256=item["probe_sha256"])
    changes.append(dict(group=4, family=q["family"], old_path=q["review_file"], old_sha256=q["sha256"],
                        replacement=item["path"], sha256=item["sha256"], frame_delta=0,
                        reason="SOURCE_ORDINAL_ALPHA_AND_PREMIA_TEXT", approval=False, publish=False))
    excluded = {x["sha256"] for x in held} | {x["old_sha256"] for x in changes}
    check(len(queue) == len({x["sha256"] for x in queue}) == len({x["family"] for x in queue}) == 25 and
          [x["group"] for x in queue] == sorted(set(range(1, 36))-watch.HOLD) and
          sum(int(x["frame_count"]) for x in queue) == 74896 and
          all(x["sha256"] not in excluded and not watch.gate.history_hold(x["sha256"]) and
              x["human_status"] == "HUMAN_PLAYBACK_REQUIRED" and x["automatic_qa"] == "PASSED" and
              x["audio_profile"] == ("silent" if x["edition"] == "material" else "no_bgm") for x in queue),
          "invalid playlist")
    for x in queue[1:]:
        history.link(pins, Path(x["review_file"]), x["sha256"])
        history.link(pins, Path(x["evidence_path"]), x["evidence_sha256"])
    return queue, held, changes, watch.hub.playlist(queue)


def build(root, dest, create):
    pins = {}
    files, line, meta, entry, base, chapters = preflight(root, pins)
    qa, media, labels = {}, [], {}
    with TemporaryDirectory(dir=root, prefix="food_blocks_") as t:
        scratch = Path(t)
        if create:
            encode_block(scratch, "k0.mp4", entry)
        for lang in LANG:
            temp = scratch/lang
            temp.mkdir()
            label = subtitle(base, lang, meta, pins, temp)
            labels[lang] = sha(label)
            if dest is None:
                continue
            row, qa[lang] = one(temp, dest, create, files[lang], entry, base, label, chapters)
            media.append(dict(**row, path=str(root/OUT/FILES[lang])))
    check(len(set(labels.values())) == 3, "language layers identical")
    if dest is None:
        print("preflight", line, labels)
        return
    check(len({x["sha256"] for x in media}) == 3 and len({x["aac"] for x in qa.values()}) == 1 and
          len({x["entry"]["decoded"] for x in qa.values()}) == 1, "edition consistency")
    evidence = dict(schema="native416_entry_premia_v407", status="HUMAN_PLAYBACK_REQUIRED", family="ac0908",
                    script_lf_sha256=sha(Path(__file__).read_bytes().replace(b"\r\n", b"\n")),
                    new_child_local_cues=0, untouched_timing_basis="v291; no new claim outside verified windows",
                    preset=ENCODE, media=media, checks=qa, reviewed_windows=[[0, 165], [3237, 3417]],
                    encoder=subprocess.check_output(["ffmpeg", "-version"]).decode().splitlines()[0],
                    subtitle=line, chapters=chapters, event_containers=17, editorial_chapters=14,
                    whole_route_verified=False, imported_v291_audio=True, title_se_hold_frames=78,
                    premia_layer_frames=[60, 120], conditional_frames_not_appended=80, runtime_playback_verified=False,
                    source_media_modified=False, uploaded=False, strict_no_bgm=True)
    proof = history.json_bytes(evidence)
    queue, holds, changes, data = refresh(root, pins, proof, media[-1])
    summary = dict(review_groups=25, playlist=str(root/watch.hub.HUB/NAME), sha256=sha(data),
                   total_frames=74896, seconds=74896/30, languages=dict(zh=12, none=11, material=2),
                   changed_from_v405=[4], changed_from_v23=[4, 18, 19, 20, 33], held_groups=sorted(watch.HOLD),
                   unchanged_frames_per_edition=3566, separate_pending_effect_audit=[6], approved=False, upload=False)
    out = legacy.br.speech.previous.policy.outputs(summary, pins, FIRST_WATCH=queue, REVISIONS=changes, HOLDS=holds)
    out["PRODUCTION_VERIFICATION.json"] = proof
    hashes = {k: sha(v) for k, v in out.items() if k != "SHA256SUMS.txt"}
    hashes.update({FILES[x["edition"]]: x["sha256"] for x in media})
    out["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items())).encode("utf8")
    if create:
        history.save(dest, out)
    check(set(p.name for p in dest.iterdir()) == set(hashes) | {"SHA256SUMS.txt"} and
          all(file_sha256(dest/k) == v for k, v in hashes.items()) and
          all((dest/k).read_bytes() == v for k, v in out.items()), "altered artifacts")
    print("sums", sha(out["SHA256SUMS.txt"]), "playlist", sha(data))
    return queue, data


def run(root, mode):
    dest, hub = root/OUT, root/watch.hub.HUB
    check(hub.resolve(strict=True).parent == root and (hub/"CURRENT_REVIEW").resolve(strict=True) ==
          (hub/"releases"/watch.hub.RELEASE).resolve(strict=True), "unexpected hub")
    if mode == "preflight":
        return build(root, None, False)
    path = hub/NAME
    check(mode in ("save", "verify"), "mode")
    if mode == "save" and not dest.exists():
        check(not path.exists(), "unexpected playlist")
        with TemporaryDirectory(dir=root, prefix="restaurant_revision_") as tmp:
            stage = Path(tmp)/OUT
            stage.mkdir()
            queue, data = build(root, stage, True)
            check(not dest.exists(), "concurrent release")
            stage.rename(dest)
    else:
        check(dest.resolve(strict=True).parent == root and not dest.is_symlink(), "wrong output")
        queue, data = build(root, dest, False)
    check(all(file_sha256(Path(x["review_file"])) == x["sha256"] and
              file_sha256(Path(x["evidence_path"])) == x["evidence_sha256"] for x in queue), "index changed")
    if mode == "save":
        watch.publish(path, data)
    check(not path.is_symlink() and path.read_bytes() == data, "playlist changed")
    print(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
