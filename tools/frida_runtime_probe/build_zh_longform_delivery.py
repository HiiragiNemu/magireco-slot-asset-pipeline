"""Flat, offline, Slot-only repost handoff; never modify or publish the sources.

Use python -m tools.frida_runtime_probe.build_zh_longform_delivery {plan,build,verify}.
The list is deliberately positive: neither resolution, a zh filename, historical
approval, nor lack of a prior upload is a content classifier.
"""
import argparse
from pathlib import Path
import json
import os
import subprocess as sp
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_first_watch_burns as burn
from . import build_native416_review_priority as review
from . import zh_longform_corrections_v611 as fixes
from .audit_final_media_history import check, file_sha256, sha

pg = burn.pg
history = pg.geo.history
sr = pg.sr
ROOT = Path(r"D:\magia\MyProducts\casino\magireco_corrected_research_20260612")
OUT = "B站_Slot原创中文长片_v611_20261217"
FF = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-xerror"]
# Natural compilations first; slot-specific game presentations follow.
PROGRAMMES = {
    4: ("ac0908", "01_由比鹤乃的万万岁料理·六种菜品与特别套餐", 12, "两种开场、菜品选择与结果演出"),
    7: ("ac7206", "02_阿莉娜的画作·两种开场与六种画面", 14, "绘画分歧及字样变化；不含另项计数玩法"),
    8: ("ac7210", "03_八千代与鹤乃的火箭突击", 4, "突击结果演出，五段原画"),
    22: ("ac0911", "04_黑江邀请彩羽前往神滨·十四条挑战路线", 12, "含剧情引子与老虎机挑战分歧，并非单纯回顾"),
    40: ("ac0914", "05_传闻讲述人·五则传闻与六种预告", 42, "传闻预告、颜色与机会演出，主体图层合集"),
    37: ("ac5004", "06_连接机会·六色标题与待机演出", 6, "连接机会的六种标题与独立待机循环"),
    38: ("ac5001_ac5101", "07_Magia攻击·抽卡、十人变身与光卡结果", 1, "抽卡和光卡分歧；只有一句对白，非全程有声"),
    41: ("ac0906_ac0912", "08_小丘比的六种动作与大小轮盘", 66, "轮盘动作、胜负变化；主体演出，部分灰底"),
    "ac5208": ("ac5208", "09_三组魔法少女的追击演出", 7, "特化追击拉杆、轮盘与决定音，三次追击"),
    "ac5303": ("ac5303", "10_阿莉娜的愤怒·追加演出", 4, "颜料、眼部特写与拳击等四段追加演出"),
}
HIST = {
    "ac5208": "AA9F616D93B7D0235213D37662464D77E024BF909A19A3C7EDC0CC7DF57EA1CA",
    "ac5303": "2E99459906E30113A292D58131BC38B6E181816DB99A84C8F85857FAFAAFF2B3",
}
LINK = {8, 38, 41}


def one(seq):
    result, = seq
    return result


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def probe(path):
    x = json.loads(sp.check_output(["ffprobe", "-v", "error", "-show_streams", "-show_chapters",
                                    "-of", "json", path], timeout=30))
    v = one(s for s in x["streams"] if s["codec_type"] == "video")
    check(v["codec_name"] == "h264" and v["avg_frame_rate"] == "30/1" and
          v["r_frame_rate"] == "30/1" and float(v["start_time"]) == 0, str(path))
    audio = [s for s in x["streams"] if s["codec_type"] == "audio"]
    if audio:
        a = one(audio)
        check((a["codec_name"], a["sample_rate"], a["channels"]) == ("aac", "48000", 2), str(path))
        audio = [a["start_time"], a["duration_ts"], a["time_base"], a["nb_frames"]]
    return dict(width=v["width"], height=v["height"], frames=int(v["nb_frames"]), audio=audio,
                chapters=[[s["start_time"], s["end_time"], s.get("tags", {}).get("title", "")] for s in x["chapters"]])


def audio_hash(path):
    output = sp.check_output(FF + ["-i", path, "-map", "0:a:0", "-c:a", "copy",
                                  "-f", "hash", "-hash", "sha256", "-"], timeout=90)
    return output.decode().strip().split("=")[1].upper()


def frame(ms):
    return (ms * 30 + 999) // 1000


def history_tracks(k, path):
    raw = sr.parse_srt(path)
    old, new = [], []
    for i, cue in enumerate(raw, 1):
        start, end, text = cue["start_ms"], cue["end_ms"], cue["text"]
        old.append([frame(start), frame(end), text])
        for a, b, t in fixes.HISTORY[k].get(i, [(None, None, text)]):
            new.append([frame(start if a is None else a), frame(end if b is None else b), t])
    return old, new


def product(k, original, master, prev, track, pins, source):
    family, title, pages, detail = PROGRAMMES[k]
    meta = probe(original)
    clean = probe(master)
    expected = (512, 288) if k in HIST else (416, 232)
    check(meta["audio"] and meta["frames"] == clean["frames"] and
          (meta["width"], meta["height"]) == (clean["width"], clean["height"]) == expected, family)
    check(len(prev) == len(track) == pages and all(0 <= a < b <= meta["frames"] and t.strip()
                                                 for a, b, t in track), family)
    differences = [i for i, (x, y) in enumerate(zip(prev, track), 1) if x != y]
    check((not differences) == (k in LINK), f"unexpected revision: {k}")
    aac = audio_hash(original)
    if clean["audio"]:
        check(audio_hash(master) == aac, f"audio mismatch {family}")
    if k in fixes.EXTRA:
        track = sorted(track + [list(x) for x in fixes.EXTRA[k]], key=lambda q: q[0])
    return dict(key=k, family=family, filename=f"{title}_{family}__zh.mp4", detail=detail, meta=meta,
                original=str(original), original_sha256=pins[str(original)], master=str(master),
                master_sha256=pins[str(master)], source=source, audio_sha256=aac, prev=prev,
                track=track, changes=differences, mode="hardlink" if k in LINK else "reburn")


def inventory(root, pins):
    def table(name, digest, *files):
        return pg.geo.readback(root, pins, name, digest, list(files))
    summary, = table(review.OUT, "0F6A8EFC192CA59E89D6220A4AEE8A319280F42991D86D7FEADCD9B94E365DFD", "SUMMARY.json")
    review_index = Path(summary["main"])/"02_全部40个版本.csv"
    active = pg.geo.pinned(pins, review_index, summary["folder_indexes"][str(review_index)])
    html = root/review.OUT/"00_打开复看.html"
    history.link(pins, html, "CAA1338274C3253CC8CF583D789BA0C402CF06A637D0C0CAFBBF64F8CEFD6102")
    entries = json.loads(html.read_text("utf-8").split('<script id="index" type="application/json">')[1].split('</script>')[0])
    editions, first, blocks = table("native416_review_inventory_v483_20261216",
        "745C3700BE86315D848487A63E35BD18729D79C379825C28924D25710386EA52",
        "GROUPS_BY_EDITION.csv", "FIRST_WATCH.csv", "BLOCKERS.csv")
    pages, = table(pg.OUT, burn.V480, "PAGES.csv")
    tracks, = table("native416_first_watch_burns_v481_20261216",
        "D913DAEE5CB8F1C2C375C6DBE8C586173502D8C2F65570A0B5B499234A52CF15", "TRACKS.csv")
    refs, = table("native416_review_audio_equivalence_v597_20261216",
        "2A33BA9C7FBB9EFB813956848792C976368C39A783A1802597A9C14D76AF62B9", "REFS.csv")
    clocks, = table("native416_vorbis_origin_v436_20261214", review.V436, "CLOCKS.csv")
    sounds = {x["sha256"]: x["path"] for x in clocks}
    products = []
    for k in PROGRAMMES:
        if k in HIST:
            continue
        entry = one(x for x in entries if int(x["group"]) == k)
        evidence = one(x for x in first if int(x["group"]) == k)
        check("_".join(entry["families"]) == PROGRAMMES[k][0] and evidence["automatic_qa"] == "PASSED"
              and evidence["audio_profile"] == "no_bgm", f"out of scope: {k}")
        history.link(pins, Path(evidence["evidence_path"]), evidence["evidence_sha256"])
        sources, via = {}, {}
        for code in ["none", "zh"]:
            v = one(x for x in editions if int(x["group"]) == k and x["edition"] == code)
            desk = one(x for x in active if int(x["组号"]) == k and x["版本"] == code.upper())
            src = Path(v["path"])
            check(v["status"] == "FIRST_WATCH" and src.samefile(desk["路径"]) and src.samefile(desk["来源"])
                  and history.link(pins, src, v["sha256"]) == desk["SHA256"] == entry["media"][code]["hash"],
                  f"source moved: {src}")
            sources[code], via[code] = src, [desk["路径"], desk["来源"]]
        old = [[int(x["first"]), int(x["end"]), x["text"]] for x in pages
               if int(x["group"]) == k and x["edition"] == "zh"]
        burn_qa = one(x for x in tracks if int(x["group"]) == k and x["edition"] == "zh")
        check(int(burn_qa["pages"]) == len(old) and int(burn_qa["frames"]) == int(entry["frames"])
              and (k not in LINK or int(burn_qa["weak"]) == 0), f"old burn: {k}")
        voice = [x for x in refs if x["group"] == str(k) and x["role"] == "VOICE"]
        for d in sorted({x["digest"] for x in voice}):
            history.link(pins, Path(sounds[d]), d)
        via.update(evidence=evidence["evidence_path"], old_burn=burn_qa, voice=voice)
        products.append(product(k, sources["zh"], sources["none"], old, entry["tracks"].get("zh", old), pins, via))
    media, approvals, paths = table("final_media_history_audit_v309_20261212",
        "036F007A413BFA343569237D41689FB69E48028506AA5DD28196E0183A753F53",
        "MEDIA.csv", "OWNER_RECHECK.csv", "PATHS.csv")
    for k, expected in HIST.items():
        record = one(x for x in approvals if x["family"] == k and x["edition"] == "zh"
                     and x["disposition"] == "KEEP_HISTORICAL_RECEIPT")
        digest = record["historical_sha256"]
        check(one(x for x in media if x["sha256"] == digest)["result"] == "NO_SIGNAL_IN_TESTED_CHECKS", k)
        matches = [Path(x["path"]) for x in paths if x["sha256"] == digest]
        p = one(x for x in matches if x.parent.name == "video" and (x.parent.parent/"subtitles").exists())
        base = p.parent.parent
        manifest = one((base/"manifests").glob("*.json"))
        doc = pg.geo.pinned(pins, manifest, expected)
        items = {}
        for name, obj in doc["artifacts"].items():
            if name in ("video_zh", "video", "subtitles_zh", "subtitles", "clean_visual_master", "qa"):
                path = base/obj["path"]
                history.link(pins, path, obj["sha256"])
                items[name.removesuffix("_zh")] = path
        check(items["video"] == p and pins[str(p)] == digest, k)
        voices = [x for x in doc["source_snapshots"] if x["label"].startswith(k+"_") and "audio request" in x["label"]]
        for x in voices:
            history.link(pins, Path(x["path"]), x["sha256"])
        prev, revised = history_tracks(k, items["subtitles"])
        via = dict(aliases=list(map(str, matches)), receipt=record["source"], manifest=str(manifest), audio=voices)
        products.append(product(k, p, items["clean_visual_master"], prev, revised, pins, via))
    check(len({p["original_sha256"] for p in products}) == len(PROGRAMMES), "duplicate programme")
    return products, blocks


def style_inputs(pins, root):
    style, fonts = pg.resources(root, pins)
    large = pg.geo.pinned(pins, Path(pg.__file__).parent/"subtitle_layout_profiles"/
                          "project_approved_zh_video_subtitle_layout_v1.json",
                          "1E03D45962466EA95EFC4FEF49AB1245FF2E7C320D0D29610DFC227B673F8701")
    return {416: style, 512: large}, fonts


def caption_spec(z, tmp, styles, fonts):
    width = z["meta"]["width"]
    style = styles[width]
    size = 15 if z["key"] in (4, 7, 22) else 18
    if z["mode"] == "reburn" and width == 416:
        batch = [dict(text=t, font_dir="noto", size=size) for _, _, t in z["track"]]
        small, wide = [pg.probe(tmp, batch, style, fonts, pad) for pad in (0, pg.PAD)]
        for a, b in zip(small, wide):
            m = pg.measure(a, b)
            check(m["lost"] == 0 and m["x0"] >= 2 and m["x1"] <= width-2, "subtitle overhang")
    cues = [dict(start_ms=a*1000//30, end_ms=b*1000//30, text=t) for a, b, t in z["track"]]
    sr.write_srt(tmp/"probe.srt", cues)
    check(sr.parse_srt(tmp/"probe.srt") == cues, "SRT round trip")
    return pg.filter_spec(style, size, fonts["noto"], 0)


def render(z, dest, tmp, vf):
    if z["mode"] == "hardlink":
        os.link(z["original"], dest)
        return
    # Map video only from the clean source. Never re-encode the original AAC.
    cmd = FF + ["-n", "-i", z["master"], "-i", z["original"], "-map", "0:v:0", "-map", "1:a:0",
                "-map_chapters", "1", "-map_metadata", "1", "-vf", vf, "-fps_mode", "passthrough",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "13",
                "-c:a", "copy", "-movie_timescale", "48000" if z["key"] in (37, 40) else "1000",
                "-movflags", "+faststart", dest]
    sp.run(cmd, cwd=tmp, check=True, timeout=900)


def mask_frames(z):
    n = z["meta"]["frames"]
    active = np.zeros(n, "i1")
    for a, b, text in z["track"]:
        check(0 <= a < b <= n and text.strip(), "bad cue span")
        active[a:b] += 1
    check(active.max() <= 2, "too many concurrent cues")
    return active


def burn_compare(z, path, tmp, vf):
    """Decode both videos; compare the whole caption band against independent renders."""
    w = z["meta"]["width"]
    h = z["meta"]["height"]
    crop = f"extractplanes=y,crop={w}:100:0:{h-100}"
    graph = f"[0:v]split=2[p][q];[p]{crop}[a];[q]{vf},{crop}[b];[a][b]vstack=inputs=2[out]"
    raw = ["-an", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    cmd = FF + ["-i", z["master"], "-filter_complex", graph, "-map", "[out]"] + raw
    out = FF + ["-i", path, "-vf", crop] + raw
    active = mask_frames(z)
    worst = 0.0
    residual = 0
    with burn.pipe(sp.Popen(cmd, cwd=tmp, stdout=sp.PIPE)) as left, \
            burn.pipe(sp.Popen(out, cwd=tmp, stdout=sp.PIPE)) as right:
        for i in range(0, len(active), 48):
            expected = active[i:i+48] > 0
            n = len(expected)
            ab = np.frombuffer(left.read(n*200*w), "u1").reshape(n, 2, 100, w).astype("i2")
            actual = np.frombuffer(right.read(n*100*w), "u1").reshape(n, 100, w).astype("i2")
            ink = np.abs(ab[:, 1] - ab[:, 0]) > 32
            count = ink.sum((1, 2))
            check(np.array_equal(count > 10, expected), f"subtitle frame drift {z['key']} at {i}")
            check(not ink[:, (0, -1), :].any() and not ink[:, :, (0, -1)].any(), "edge clipping")
            err = np.abs(actual - ab[:, 1])
            worst = max(worst, float(((err*ink).sum((1, 2))/np.maximum(count, 1)).max()))
            residual = max(residual, int((err > 64).sum((1, 2)).max()))
    check(worst < 12 and residual < 12, f"burn deviation {worst=} {residual=}")
    return dict(test="clean+reconstructed captions vs decoded MP4", frames=len(active),
                active=int(np.count_nonzero(active)), concurrent=int((active == 2).sum()),
                worst_ink_mae=round(worst, 4), peak_pixels_gt_64=residual)


def test_video(z, path, tmp, vf):
    digest = file_sha256(path)
    check(probe(path) == z["meta"], f"chapter or media drift: {path}")
    check(audio_hash(path) == z["audio_sha256"], f"audio changed: {path}")
    if z["mode"] == "hardlink":
        check(path.samefile(z["original"]) and digest == z["original_sha256"], "not a hardlink")
        sp.run(FF + ["-i", path, "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"],
               check=True, timeout=300)
        qa = dict(test="byte-identical to v481 caption test + fresh full decode",
                  frames=z["meta"]["frames"], metrics_sha256=z["source"]["old_burn"]["metrics_sha256"])
    else:
        check(digest != z["original_sha256"] and not path.samefile(z["original"]), "not revised")
        qa = burn_compare(z, path, tmp, vf)
        sp.run(FF + ["-i", path, "-map", "0:a:0", "-f", "null", "-"], check=True, timeout=150)
    return dict(filename=z["filename"], sha256=digest, audio=z["audio_sha256"], **qa)


def prepare(root):
    pins = {}
    products, blocks = inventory(root, pins)
    styles, fonts = style_inputs(pins, root)
    for module in (fixes, pg, sr):
        history.link(pins, Path(module.__file__))
    for z in products:
        mask_frames(z)
        with TemporaryDirectory() as td:
            caption_spec(z, Path(td), styles, fonts)
    return products, blocks, pins, styles, fonts


def stage_media(root, build):
    products, blocks, pins, styles, fonts = build
    target = root/OUT
    stage = root/("." + OUT + ".staging")
    check(not target.exists() and not stage.is_symlink(), "existing release or redirected staging")
    stage.mkdir(exist_ok=True)
    plan = json_bytes(dict(inputs=pins, programmes=products))
    planfile = stage/"计划.json"
    if planfile.exists():
        check(json.loads(planfile.read_bytes()) == json.loads(plan), "resume input drift")
    else:
        check(not any(stage.iterdir()), "foreign staging")
        planfile.write_bytes(plan)
    for name in ("MP4", "记录", "记录/字幕", "记录/帧核验"):
        (stage/name).mkdir(exist_ok=True)
        check((stage/name).resolve() == stage.resolve()/name, "unexpected redirect")
    for z in products:
        dest = stage/"MP4"/z["filename"]
        receipt = stage/"记录"/"帧核验"/(z["family"]+".json")
        srt = stage/"记录"/"字幕"/(z["family"]+".srt")
        with TemporaryDirectory() as td:
            temp = Path(td)
            vf = caption_spec(z, temp, styles, fonts)
            data = (temp/"probe.srt").read_bytes()
            if not srt.exists():
                srt.write_bytes(data)
            check(srt.read_bytes() == data, "SRT mismatch")
            if not dest.exists():
                partial = stage/("pending_"+z["family"]+".mp4")
                check(not partial.exists(), f"preserve prior attempt {partial}")
                render(z, partial, temp, vf)
                partial.rename(dest)
            if receipt.exists():
                check(file_sha256(dest) == json.loads(receipt.read_bytes())["sha256"], "staged video drift")
            else:
                qa = test_video(z, dest, temp, vf)
                receipt.write_bytes(json_bytes(qa))
            print("checked", z["family"], receipt.read_text("utf-8").strip(), flush=True)
    return stage


def pcm(path):
    return np.frombuffer(sp.check_output(FF + ["-i", path, "-ar", "48000", "-ac", "1",
                         "-f", "f32le", "-"], timeout=60), "<f4").astype(float)


def locate_sound(mix, raw, at):
    # Cross-check a predicted onset, not a general voice detector.
    tone = raw[:min(67200, len(mix)-at)]
    n = len(tone)
    length = 1 << (len(mix)+n-1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(mix, length)*np.fft.rfft(tone[::-1], length), length)[n-1:len(mix)]
    lo = max(0, at-8000)
    index = lo+int(np.argmax(corr[lo:at+8001]))
    norm = np.linalg.norm(tone)*np.linalg.norm(mix[index:index+n])
    check(norm > 0, "empty match")
    cosine = float(corr[index]/norm)
    check(abs(index-at) < 800 and cosine > 0.35, "reference missing or displaced")
    return index, round(cosine, 5)


def crosscheck_history(root, products):
    """Close the old child-only timing flags using existing, local presentation records."""
    import struct
    from zipfile import ZipFile
    from . import audit_native416_parent_callbacks as c
    old = {z["family"]: z for z in products if z["key"] in HIST}
    origin = c.base.paths(root)
    origin["timeline"] = root/"z2d_audio_timeline_v2/event_sound_timeline.csv"
    cover = root/"native416_review_coverage_v286_20261212"/"SUMMARY.json"
    check(file_sha256(cover) == c.COVERAGE, "unbound coverage")
    refs = c.load(cover)["inputs"]
    binary = c.verified(refs["binary"])
    for k, digest in c.EXTRA.items():
        check(file_sha256(origin[k]) == digest, k)
    apk = origin["requests"].parent.parent/"split_InstallTimePack.apk"
    with ZipFile(apk) as pack:
        gb, gi, zb, zi = (pack.read("assets/"+k+".bin") for k in ("gdb", "gdb_add", "z2d", "z2d_add"))
    members = [c.digest(v) for v in (gb, gi, zb, zi)]
    check(members == [
        "641C1B98353BF01365394F25E8B038A22B5F479AED0B536C88CC79AA0C9349D1",
        "37C62FA440A8D3CE528FEC479946C615F2F0E5158E5B32557C328AFC9C0D939A",
        "146BC4016362A3924FFF921DCF4662F282368A9FD8DD554C2343B4F67031E94C",
        "9ED7CB4E4670673356E3BF371AFA0CE1DD7B59591DCC81A6001F91B451DD7C6E"], "presentation input drift")
    selected, data, mixes, stems = {}, {}, {}, {}
    for k, z in old.items():
        manifest = c.load(Path(z["source"]["manifest"]))
        check(manifest["audio_profile"] == "no_bgm", "wrong mix")
        mixes[k] = pcm(z["original"])
        for rec in manifest["timeline"]:
            name = rec["event"]
            selected[name] = rec["start_frame"]
            x = one(x for x in manifest["source_snapshots"] if x["label"] == name+" v20 production manifest")
            data[name] = c.load(c.verified(x))
        for x in z["source"]["audio"]:
            label = x["label"].split()
            stems[label[0], label[-1]] = x
    routes = {(x["base_name"], x["scene_name"]) for x in c.rows(c.verified(refs["routes"]))
              if x["scene_name"] in selected and x["route_status"] == "ok"}
    check(len(selected) == len(routes) == 7, "old event count")
    timeline = [x for x in c.rows(origin["timeline"]) if x["event_name"] in selected]
    callbacks = {v["z2d_name"]: v for v in c.rows(origin["callbacks"]) if v["callback_index"] == "0"}
    scenes = c.gd.read_gdb_archive_names(binary)
    hosts = c.scan_hosts(scenes, gb, struct.unpack("<292I", gi), routes, set(old), callbacks)
    names = c.z2.read_native_relative_name_table(binary, c.z2.NAME_TABLE_OFFSET, c.z2.NAME_COUNT)
    _, buses = c.read_sound_divide_values(binary, {int(v["sound_resource_id"]) for v in timeline})
    records = []
    for v in timeline:
        host = v["z2d_name"]
        k, event, blob, digest, duration = hosts.pop((int(v["gdb_record_offset_hex"], 16), host))
        check(event == v["event_name"] and c.digest(blob) == digest, "scene")
        cb = callbacks[host]
        idx = int(cb["z2d_index"])
        lo, hi = struct.unpack_from("<II", zi, 4*idx)
        chunk = zb[lo:hi]
        request = str(c.base.callback_id(chunk, cb))
        header = c.parse_z2d_header(chunk)
        check(names[idx] == host and request == v["sound_request_id"] and
              header["filename"] == host+".z2d" and header["frame_rate"] == 30 and
              float(v["callback_exec_frame"]) == 0 and cb["ogg_name"] == v["ogg_name"], "child")
        key = c.motion_key(blob, v["z2d_filename"], header["scene_frame_count"])
        check(c.comparison(v["absolute_start_frame"], key) == "SAME_START", "no matching parent key")
        local = key["fields"][0]
        bus = c.VOLUME_BUS[buses[int(v["sound_resource_id"])]]
        check(bus in ("VOICE", "SE"), "wrong audio role")
        row = dict(event=event, request=request, role=bus, parent_sha256=digest, parent_frames=duration,
                   host=host, child_sha256=c.digest(chunk), key=key, programme_base=selected[event])
        if (event, request) not in stems:
            absent = data[event]["composition_plan"]["excluded_audio_request_ids"]
            check(event == "ac5208_003" and request in absent and request in {"8352", "451"}, "missing request")
            records.append(dict(row, status="explicitly excluded from original mix"))
            continue
        stem = stems[event, request]
        check(Path(stem["path"]).name == cb["ogg_name"], "mismatched stem")
        sound = one(q for q in data[event]["audio"] if q["request_id"] == request)
        ms = sound["start_ms"]
        if request == "5173":
            run = c.load(c.verified(one(data[event]["runtime_event_manifest_sources"])))
            cue = one(t for t in run["sound_assets"] if t["request_id"] == request)
            check(cue["relative_ms"] == ms == 271, "logged cue")
            evidence = "runtime"
        else:
            check(abs(ms*30-local*1000) <= 15, "unexpected source start")
            evidence = "parent_key"
        pos, conf = locate_sound(mixes[k], pcm(stem["path"]), selected[event]*1600+ms*48)
        records.append(dict(row, status=evidence, mixed_sample=pos, source_ms=ms, cosine=conf,
                            source_sha256=stem["sha256"], subtitle_frame=round(pos/1600) if bus == "VOICE" else None))
    check(not hosts and len(records) == 17, "parent inventory")
    for k, z in old.items():
        starts = sorted(x["subtitle_frame"] for x in records if x["event"].startswith(k) and x.get("subtitle_frame"))
        check(starts == [q[0] for q in z["track"]], f"caption/voice mismatch {k}")
    return dict(archive=str(apk), members_sha256=members, records=records)


# Specific entries in the official sound/event sheet, not generic "contains story".
SIGNATURES = {
    4: {"ac0908_001": "万々歳", "ac0908_002": "桃まん", "ac0908_003": "中華ｸﾗｹﾞ"},
    7: {"ac7206_001": "絵画_始弱", "ac7206_002": "絵画_始強"},
    8: {"ac7210_001": "ﾛｹｯﾄ特攻", "ac7210_005": "【CU】"},
    22: {"ac0911_004": "告中", "ac0911_009": "発展", "ac0911_010": "CZ"},
    40: {"ac0914_003": "ｳﾜｻさん", "ac0914_020": "前兆"},
    37: {"ac5004_001": "ｺﾈｸﾄﾁｬﾝｽ", "ac5004_006": "タイトル虹"},
    38: {"ac5001_001": "ガチャ導入", "ac5101_001": "光ｶｰﾄﾞ", "ac5101_003": "変身確定"},
    41: {"ac0906_001": "QB通過", "ac0912_002": "ルーレット音", "ac0912_003": "CHANCE"},
    "ac5208": {"ac5208_001": "弱_さやか", "ac5208_002": "中_杏子", "ac5208_003": "強_まどほむ"},
    "ac5303": {"ac5303_002": "上乗せ", "ac5303_003": "1停CU", "ac5303_004": "上乗せ"},
}


def classify(root, products, blocks):
    pins = {}
    ref, = pg.geo.readback(root, pins, "native416_review_coverage_v342_20261213",
        "29E08BB8D6F46FCE6E808BDBEF3D1D8AACEDCBA1AB98E41A54CAC2061BC4CCF8", ["SUMMARY.json"])
    info = ref["inputs"]["events"]
    table = pg.geo.pinned(pins, Path(info["path"]), info["sha256"])
    check(set(SIGNATURES) == set(PROGRAMMES) == {z["key"] for z in products}, "scope changed")
    denied = {x["family"] for x in blocks}
    check(len(denied) == 16 and {"ac1102", "ac6003", "ac6004", "ac6005"} <= denied, "blockers")
    for z in products:
        family = z["family"]
        check(family == PROGRAMMES[z["key"]][0] and denied.isdisjoint(family.split("_")), "hold")
        for event, label in SIGNATURES[z["key"]].items():
            row = one(x for x in table if x["primary_animation"] == event and x["root"] in family.split("_"))
            check(label in row["sound_labels"], event)
            yield dict(成片=z["filename"], 演出=z["detail"], 事件=event, 事件键=row["event_key"],
                       官方标签=row["sound_labels"], 事件表=info["path"], SHA256=info["sha256"])


def edits(z):
    # Compare pages before inserting the two previously uncaptioned voices.
    added = [list(x) for x in fixes.EXTRA.get(z["key"], ())]
    revised = [x for x in z["track"] if x not in added]
    for old, new in zip(z["prev"], revised, strict=True):
        if old != new:
            yield old, new
    for new in added:
        yield [None, None, ""], new


def stamp(frames):
    sec = frames/30
    return f"{int(sec//60):02}:{sec % 60:06.3f}"


def flat(directory, products):
    files = list(directory.iterdir())
    check({f.name for f in files} == {z["filename"] for z in products} and
          len(files) == len(products) and all(f.is_file() and not f.is_symlink()
          and f.name.endswith("__zh.mp4") and f.resolve().parent == directory.resolve()
          for f in files), "stray or missing upload file")


def validate_media(folder, products, styles, fonts, deep):
    flat(folder/"MP4", products)
    digests = set()
    for z in products:
        dest = folder/"MP4"/z["filename"]
        receipt = folder/"记录"/"帧核验"/(z["family"]+".json")
        q = json.loads(receipt.read_bytes())
        check(q["sha256"] == file_sha256(dest) and q["sha256"] not in digests and
              q["audio"] == z["audio_sha256"] and q["frames"] == z["meta"]["frames"]
              and q["filename"] == z["filename"] and probe(dest) == z["meta"], "output drift")
        check((z["mode"] == "hardlink") == dest.samefile(z["original"]), "wrong link mode")
        digests.add(q["sha256"])
        if deep:
            with TemporaryDirectory() as td:
                tmp = Path(td)
                vf = caption_spec(z, tmp, styles, fonts)
                check((tmp/"probe.srt").read_bytes() ==
                      (folder/"记录"/"字幕"/(z["family"]+".srt")).read_bytes(), "track drift")
                check(test_video(z, dest, tmp, vf) == q, "QA mismatch")


def report(root, folder, data, evidence, history_checks):
    products, blocks, pins, styles, fonts = data
    sources, diffs = [], []
    notes = ["# 只取 MP4 文件夹内的中文版，按文件名前两位排序", "",
             "本批重投，不按过去是否投稿过滤。01–04 是剧情与选项，05–10 是玩法演出合集。"
             "按成片有没有 Slot 专属分歧、演出和玩法选片，不承诺每个镜头都是机型新绘。",
             "不含编号 STORY、SP 动画回顾、六则传闻战导入、独立素材、单路线拆条及技术暂缓和隔离项目。"
             "旧批准只留作原片记录，不代替新压制版本的播放确认。未上传。", "",
             "00:26.600–00:31.167 检查第 02 部的「纯粹的革命」，00:33.133 接下一句。"
             "第 09 部 00:03.633 和 00:10.133 有两处按键喊声；第三段只保留原声中同时出现的两个人声。",
             "第 05 部是前景合集；第 07 部含抽卡、变身素材和 08:13.933 起的无声飞牌对照；"
             "第 08 部前 19.1 秒为灰底动作，之后是轮盘。第 09、10 部是较短的整组历史演出，不是新拆的路线。",
             "牧场属于目标类型，但旧片重复且顺序有误；修订对照仍有听写和胜利叠层待核，不混入本次投稿。",
             "有意排除 BGM，保留已验证对白与音效。原生分辨率、30 fps、AAC 48 kHz 双声道。"
             "字幕已在画面中，记录中的 SRT 仅供核对。硬链接勿原地修改。回退直接用原片位置表所列原路径。", ""]
    for z in products:
        q = json.loads((folder/"记录"/"帧核验"/(z["family"]+".json")).read_bytes())
        video = root/OUT/"MP4"/z["filename"]
        changes = list(edits(z))
        notes.append(f"- {stamp(q['frames'])} · {video.name}：{z['detail']}。字幕修改 {len(changes)} 处。")
        sources.append(dict(文件名=video.name, 建议分P名=PROGRAMMES[z["key"]][1][3:]+" 中文版",
            机型演出=z["detail"], 字幕="ZH 内嵌", 操作="用户自行重投", 目标BV="用户自选中文投稿",
            时长=stamp(q["frames"]), 分辨率=f"{z['meta']['width']}×{z['meta']['height']}", 帧数=q["frames"],
            字幕条数=len(z["track"]), 修订处数=len(changes), 处理="硬链接" if not changes else "无字底片重新压字幕，原声直拷",
            交付绝对路径=str(video), 成片SHA256=q["sha256"], 原中文片=z["original"], 原片SHA256=z["original_sha256"],
            无字底片=z["master"], 底片SHA256=z["master_sha256"], 原始AAC包SHA256=z["audio_sha256"],
            旧入口=z["source"].get("receipt") or z["source"]["zh"][0],
            自动核验="通过", 人工记录="用户选作成品；修改版未另行试听" if changes else "用户选作成品，沿用未改文件"))
        for (a, b, old), (x, y, new) in changes:
            diffs.append(dict(文件名=video.name, 位置=stamp(x), 原起帧=a, 原止帧不含=b, 新起帧=x, 新止帧不含=y,
                         原文=old, 修订=new, 原因="原混音有声无字" if a is None else "修订文字" if old != new else "修订时段"))
    skipped = [dict(范围=x["family"], 项目=x["title"], 状态=x["status"], 原因=x["reason"], 下一步=x["next_action"])
               for x in blocks]
    for family, title, reason in [
        ("ac7101–ac7109", "编号 STORY 1–8", "长文介绍与动画回顾，不是本次目标"),
        ("ac7112–ac7117", "六组 SP 长片", "以动画剧情回放为主；不是本次目标"),
        ("ac0931", "六则传闻战导入", "选入的段落是回顾导入，没有足够独立机型演出"),
        ("ac5301", "阿莉娜的艺术宣言旧 P14", "同一段重复 7.5 秒，旧稿不能直接重投")]:
        skipped.append(dict(范围=family, 项目=title, 状态="排除", 原因=reason, 下一步="保留原档，不投稿"))
    total = sum(z["meta"]["frames"] for z in products)
    summary = dict(folder=str(root/OUT/"MP4"), files=len(products), frames=total, duration=stamp(total),
                   captions=sum(len(z["track"]) for z in products), edits=len(diffs),
                   changes_text=sum(x["原因"] == "修订文字" for x in diffs),
                   added=sum(x["原因"] == "原混音有声无字" for x in diffs),
                   timing_only=sum(x["原因"] == "修订时段" for x in diffs),
                   hardlinks=len(LINK), reburn=len(products)-len(LINK), source_audio_changed=0,
                   originals_moved=0, uploaded=False, numbered_story=0, sp=0,
                   human_replay_of_changes=False, deprecated_versions_included=False)
    check((total, summary["captions"], len(diffs), summary["added"]) == (59943, 170, 47, 2), "receipt totals")
    return {"说明.md": ("\n".join(notes)+"\n").encode("utf-8-sig"),
            "原片位置与投稿清单.csv": history.csv_bytes(sources),
            "字幕修订对照.csv": history.csv_bytes(diffs),
            "记录/未纳入.csv": history.csv_bytes(skipped),
            "记录/演出分类依据.csv": history.csv_bytes(evidence),
            "记录/两部旧片父级与实声核对.json": json_bytes(history_checks),
            "记录/总核验.json": json_bytes(summary)}


def manifest(folder):
    files = sorted(p for p in folder.rglob("*") if p.is_file() and p != folder/"SHA256SUMS.txt")
    return "".join(f"{file_sha256(p)}  {p.relative_to(folder).as_posix()}\n" for p in files).encode()


def publish(root, mode):
    data = prepare(root)
    products, blocks, pins, styles, fonts = data
    evidence = list(classify(root, products, blocks))
    historical = crosscheck_history(root, products)
    print(mode, "sources checked", len(products), "labels", len(evidence), "legacy callbacks", len(historical["records"]), flush=True)
    if mode == "plan":
        return
    target = root/OUT
    folder = stage_media(root, data) if mode == "build" else target
    check(json.loads((folder/"计划.json").read_bytes()) == dict(inputs=pins, programmes=products), "plan drift")
    validate_media(folder, products, styles, fonts, deep=True)
    records = report(root, folder, data, evidence, historical)
    for name, value in records.items():
        p = folder/name
        if mode == "build" and not p.exists():
            p.write_bytes(value)
        check(p.read_bytes() == value, f"report drift: {name}")
    files = {"计划.json", *records}
    for z in products:
        files.update({"MP4/"+z["filename"], "记录/帧核验/"+z["family"]+".json", "记录/字幕/"+z["family"]+".srt"})
    sums = folder/"SHA256SUMS.txt"
    if mode == "build" and not sums.exists():
        sums.write_bytes(manifest(folder))
    check({p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()} ==
          files | {"SHA256SUMS.txt"} and sums.read_bytes() == manifest(folder), "release manifest drift")
    if mode == "build":
        check(not target.exists(), "target exists")
        folder.rename(target)
        validate_media(target, products, styles, fonts, deep=False)
        check((target/sums.name).read_bytes() == manifest(target), "post-publish binding drift")
    print(records["记录/总核验.json"].decode(), "SHA256SUMS", file_sha256(target/sums.name))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["plan", "build", "verify"])
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    publish(args.root.resolve(strict=True), args.mode)
