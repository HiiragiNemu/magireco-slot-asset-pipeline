"""Extend #38 with a jointly indexed, non-session Magia Attack prologue and comparison chapter."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac5001_codec_regression as codec
from . import build_ac5101_draw_review as draw
from .audit_final_media_history import check, file_sha256, sha

edit, geo, history, guide = codec.edit, codec.geo, codec.history, codec.guide
delivery, story, base = edit.delivery, codec.story, edit.base
V432 = "FCA5348302F7C6E9914F5659B1D0FE99F09D59F8917FFAF3B65B7EE13378D420"
V449 = "6978E6E615B893895C66FE12E1C1CAF786410FF5E208EA96A0FD5AC4C0E404D6"
OLD = "58233192766415CB579A1B094666445A22CD7F535E8DC783A3893E35084AA98C"
OUT = "no_bgm_editions_v450_magia_draw_native416_20261215"
TITLE = "Magia攻击：抽卡导入、十人变身与光卡结果_ac5001_ac5101"
FILES = {lang: f"{TITLE}__{lang}.mp4" for lang in story.LANG}
A, B, SPF = codec.EDGE, codec.EDGE+draw.N, edit.SPF
N = B+726
META = guide.META
FF = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n"]
# Match the pinned v432 AVC configuration. Changing CRF can also change PPS.
ENC = ["-c:v", "libx264", "-preset", "slow", "-crf", "15", "-pix_fmt", "yuv420p",
       "-fps_mode", "passthrough", "-video_track_timescale", "15360", "-movie_timescale", "48000"]
INTS = ("chapter", "start_frame", "end_frame_exclusive", "first_sample", "end_sample_exclusive", "shared_frames")


def thematic(root, pins, sources):
    direct, components, _ = base.ogg.scope(root, pins)
    link = direct["inputs"]["requests"]
    requests = geo.pinned(pins, Path(link["path"]), link["sha256"])
    selected = {str(i) for i in range(1512, 1530)} | {"2833"}
    names = geo.keyed([x for x in requests if x["request_id"] in selected], "request_id")
    check(set(names) == selected and all(names[k]["code_name"] == v for k, v in {
        "1512": "6970_マギアタ_ガチャ導入", "1513": "7000_光ｶｰﾄﾞ出現", "1515": "7002_変身確定",
        "1527": "7040_カード_弱", "1528": "7041_カード_中", "1529": "7042_カード_強",
        "2833": "15591_iro_UT_タイトルコール_マギアアタック"}.items()), "changed draw theme")
    other = [x for x in requests if "_マギアタガチャ_" in x["code_name"]]
    unused = {"1514", "1516"} | {x["request_id"] for x in other}
    used = Counter(x["request"] for x in [*direct["callbacks"], *components]
                   if x["family"] in ("ac5001", "ac5101"))
    check(len(other) == 10 and not unused.intersection(used) and
          all("変身" in names[str(i)]["code_name"] for i in range(1517, 1527)), "different request scope")
    # Unassigned voices can support the terminology, not a new voice-over.
    terms = [dict(request=x["request_id"], label=x["code_name"], bound=used[x["request_id"]],
                  include_in_mix=x["request_id"] not in unused) for x in [*names.values(), *other]]
    layers, db, _ = base.render_inputs(root, pins)
    check(len(db) == 3040 and len(sources) == 16, "different catalog")
    inventory = []
    for x in sources:
        k = x["identity"]
        siblings = [z for z in layers if z["identity"] == k and z["family"] != "ac5001"]
        if k == "patch:128":
            check(len(siblings) == len({z["event"] for z in siblings}) == 45 and
                  {z["family"] for z in siblings} == {"ac5101"}, "different shared base")
        else:
            check(not siblings, "other use of a draw layer")
        if k != "patch:143":
            check(db[k]["raw_sha256"] == x["sha256"] and all(
                [z["identity"] for z in db.values() if z[tag] == db[k][tag]] == [k]
                for tag in ("raw_sha256", "color_sha256", "visual_sha256")), "unresolved picture alias")
        inventory.append(dict(identity=k, sha256=x["sha256"], width=x["width"], height=x["height"],
                              elsewhere=len(siblings), scope="v320 direct; v308 hashes except title"))
    return terms, inventory


def timeline(rows, idx):
    """One natural first pass. Only unseen, contiguous intervals are held for slower comparison at the end."""
    codec.testclock(idx)
    check(len(rows) == 18 and [int(x["row"]) for x in rows] == list(range(1, 19)), "expected 18 differences")
    out, locations, order = [], list(range(A))+[-1]*(codec.N-A), []
    # First the other flower, then left cards, then the two other right-hand portraits with their combinations.
    for src in [rows[-1], *rows[:-1]]:
        k, a, b, p = (int(src[name]) for name in ("row", "first", "end", "offset"))
        check(71 <= a < b <= 134 and b-a >= 9 and A <= p <= codec.N-(b-a)
              and idx[k, a:b].tolist() == list(range(p, p+b-a)), "not a contiguous donor")
        # Whole-frame holds only, at least 1.2 seconds per comparison, no optical interpolation.
        dwell = (36+b-a-1)//(b-a)
        first = B+len(order)
        for q in range(p, p+b-a):
            check(locations[q] == -1, "duplicate range")
            locations[q] = B+len(order)
            order.extend([q]*dwell)
        out.append(dict(row=k, clock_first=a, clock_end=b, catalog_offset=p, hold=dwell,
                        start_frame=first, end_frame_exclusive=B+len(order), audio="silent comparison"))
    check(min(locations) == 0 and len(set(locations)) == codec.N and
          set(order) == set(range(A, codec.N)) and len(order) == N-B, "incomplete comparison")
    return out, np.array(locations), np.array(order)


def rebase(rows, fields, shift):
    translated = []
    for x in rows:
        item = dict(x)
        for key in fields:
            if item[key] != "":
                item[key] = int(item[key])+shift
        translated.append(item)
    return translated


def chapters(body, routes):
    check(len(body) == 10 and len(routes) == 45 and [int(x["row"]) for x in routes] == list(range(45)),
          "prior cards not exhaustive")
    chapters = [dict(title="序章　Magia攻击 · 抽卡导入", start_frame=0, end_frame_exclusive=A)]
    for x in rebase(body, ("start_frame", "end_frame_exclusive"), A):
        check(chapters[-1]["end_frame_exclusive"] == x["start_frame"] < x["end_frame_exclusive"],
              "chapter gap")
        chapters.append({k: x[k] for k in chapters[0]})
    check(chapters[-1]["end_frame_exclusive"] == B, "card ending")
    chapters.append(dict(title="附录　飞牌差异慢放（无声）", start_frame=B, end_frame_exclusive=N))
    out = rebase(routes, ("entry_frame", "transformation_frame", "result_frame"), A)
    for x in out:
        book = chapters[int(x["chapter"])]
        check(1 <= int(x["chapter"]) <= 10 and all(
            book["start_frame"] <= x[key+"_frame"] < book["end_frame_exclusive"]
            if x[key] else key == "transformation" and not x[key+"_frame"]
            for key in ("entry", "transformation", "result")), "route crosses chapters")
    return chapters, out


def cards_pcm(root, pins, segments, mix):
    # Restore pre-AAC PCM from original OGGs, never from an already encoded soundtrack.
    people, effects, tracks = geo.readback(root, pins, draw.base.OUT, draw.old.V420,
                                           ["CHAPTERS.csv", "SOUND.csv", "TRACKS.csv"])
    more, = geo.readback(root, pins, draw.card.card.OUT, draw.card.cv.V423, ["SOUND.csv"])
    bank = {}
    for item in effects+more:
        k, path = item["request"], Path(item["file"])
        history.link(pins, path, item["sha256"])
        data = draw.base.six.limit.audio(path)
        check(k not in bank and item["bus"] == "SE" and sha(data) == item["pcm_sha256"] and
              len(data) == int(item["decoded_samples"]), "unverified sound")
        bank[k] = data
    for x in people:
        x["cut_frames"] = int(x["cut_frames"])
    audio, proof, levels = draw.base.audio_mix(people, bank)
    check(history.csv_bytes(proof) == history.csv_bytes(tracks) and
          mix["gain"] == levels["gain"] and len(bank) == 15, "transformation sound mismatch")
    by_event = geo.keyed(people, "event")
    waves, used = [], Counter()
    for q in segments:
        for k in INTS:
            q[k] = int(q[k])
        first, end, shared = (q[k] for k in ("start_frame", "end_frame_exclusive", "shared_frames"))
        check(first*SPF == q["first_sample"] == sum(map(len, waves)) and end*SPF == q["end_sample_exclusive"],
              "card audio position")
        used.update(q["requests"].split("|"))
        if q["role"] == "transformation":
            p = by_event[q["event"]]
            wave = audio[p["start_frame"]*SPF:p["end_frame_exclusive"]*SPF]
        else:
            full, _ = draw.card.sound_prefix(bank[q["requests"]], end-first+shared)
            wave = draw.scaled(full[shared*SPF:], mix["gain"], shared)
        check(len(wave) == (end-first)*SPF and sha(wave) == q["pcm_sha256"], "card PCM changed")
        waves.append(wave)
    result = np.concatenate(waves)
    check(sum(used.values()) == 55 and set(used) == set(bank) and sha(result) == mix["pcm_sha256"], "body mix")
    return result, people, used


def inputs(root, pins):
    report, body, route, segs = geo.readback(root, pins, draw.OUT, V432,
        [META, "CHAPTERS.csv", "DIRINFO.csv", "SEGMENTS.csv"])
    original = root/draw.OUT/draw.FILE
    history.link(pins, original, OLD)
    check(len(segs) == len({q["event"] for q in segs}) == 45 and report["frames"] == draw.N == 14487 and
          report["strict_no_bgm"] and report["media"][0]["sha256"] == OLD and
          not any(report[k] for k in ("publishable", "human_approved", "runtime_exact", "full_phase_coverage")),
          "wrong prior draw")
    evidence, catalog, sound = edit.build(root)
    check(sha(evidence["SHA256SUMS.txt"]) == codec.V448, "changed projection")
    delivery.verify(root/edit.OUT, evidence, {})
    info, table, events, alt, sources = geo.readback(root, pins, edit.OUT, codec.V448,
        ["SUMMARY.json", "SELECTOR_MAP.csv", "SOUND.csv", "ALTERNATES.csv", "SOURCES.csv"])
    regression, = geo.readback(root, pins, codec.OUT, V449, ["SUMMARY.json"])
    check(regression["input"] == codec.V448 and regression["contrast_passed"] and
          regression["contrast_pairs"] == 5043 and not regression["release_allowed"], "wrong regression")
    idx = np.array([json.loads(x["catalog_index"]) for x in table], np.int32)
    comparisons, location, order = timeline(alt, idx)
    for q, index in zip(table, idx, strict=True):
        q["display_frames"] = json.dumps(location[index].tolist(), separators=(",", ":"))
    terms, inventory = thematic(root, pins, sources)
    books, shifted = chapters(body, route)
    tracks, bank, cues, _ = codec.source_clock(pins, root, events, info, sound)
    check(regression["editorial_captions"] == cues, "language mismatch")
    pcm, people, uses = cards_pcm(root, pins, segs, report["mix"])
    uses.update(x["request"] for x in tracks)
    check(uses == {x["request"]: (1 if x["request"] in ("1512", "2833") else x["bound"])
                   for x in terms if x["include_in_mix"]}, "missing / injected source")
    mix = np.zeros((N*SPF, 2), "<f4")
    mix[:A*SPF], mix[A*SPF:B*SPF] = sound, pcm
    return dict(original=original, body=report, chapters=books, routes=shifted, segments=segs, people=people,
                catalog=catalog, idx=idx, table=table, samples=comparisons, location=location, order=order,
                terms=terms, inventory=inventory, tracks=tracks, bank=bank, cues=cues, pcm=mix, uses=uses,
                refs=edit.sound.templates(root, pins), input_gain=info["sound"]["gain"])


def packets(path):
    data = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=time_base,extradata_hash:packet=pts,dts,duration,flags,data_hash",
        "-show_data_hash", "sha256", "-of", "json", str(path)], timeout=90))
    stream, = data["streams"]
    check(stream["time_base"] == "1/15360" and stream["extradata_hash"], "different AVC timebase")
    return stream["extradata_hash"], data["packets"]


def identical_packets(prior, current, shift):
    # Packet order is decode order, NOT the displayed order of B frames.
    check(len(prior) == len(current) and prior and "K" in prior[0]["flags"], "body boundary")
    for a, b in zip(prior, current, strict=True):
        check(a["duration"] == b["duration"] == 512 and a["flags"] == b["flags"] and
              a["data_hash"] == b["data_hash"] and
              all(b[t]-a[t] == shift*512 for t in ("pts", "dts")), "altered access unit or clock")
    return sha("".join(q["data_hash"] for q in prior).encode())


def protect(v, appendix):
    # Keep the encoder configuration compatible with the existing chapter stream.
    # Protect each projected low-contrast tail, including every held frame.
    order = v["order"] if appendix else np.arange(A)
    mask = np.zeros(codec.N, bool)
    for a, b in ((85, 89), (115, 121), (129, 134), (154, A)):
        mask[v["idx"][:, a:b]] = True
    qp = np.where(mask[order], 1, 8)
    bounds = [0, *(np.flatnonzero(qp[1:] != qp[:-1])+1), len(qp)]
    return "fast-pskip=0:zones="+"/".join(f"{a},{b-1},q={qp[a]}" for a, b in zip(bounds, bounds[1:]))


def picture_segment(path, film, vf, folder, options, keys):
    times = ",".join(f"{k/30:.9f}" for k in keys)
    cmd = [*story.rocket.READ, "-an", "-vf", "setsar=1"+(","+vf if vf else ""), "-force_key_frames", times,
           *ENC, "-x264-params", options, str(path)]
    subprocess.run(cmd, input=memoryview(film).cast("B"), cwd=folder, check=True, timeout=150)


def sections(v):
    return ([0, 33, 66, 71, 75, 95, 108, 130, 154, 181, 211],
            [item["start_frame"]-B for item in v["samples"]])


def mux(tmp, folder, lang, v, vf, config):
    intro, tail = tmp/f"intro_{lang}.mp4", tmp/"variants.mp4"
    intro_keys, tail_keys = sections(v)
    if not tail.exists():
        picture_segment(tail, v["catalog"][v["order"]], None, folder, protect(v, True), tail_keys)
        (tmp/"chapters.txt").write_bytes(guide.markers(v["chapters"]))
        v["pcm"].tofile(tmp/"sound.pcm")
        check(file_sha256(tmp/"sound.pcm") == sha(v["pcm"]), "changed audio scratch")
    picture_segment(intro, v["catalog"][:A], vf, folder, protect(v, False), intro_keys)
    check(all(packets(path)[0] == config for path in (intro, tail)), "incompatible decoder parameters")
    # Lossless stream-copy of the complete old video track. Do not concatenate old AAC packets.
    listing = ["ffconcat version 1.0"]
    for path, frames in ((intro, A), (v["original"], draw.N), (tail, N-B)):
        name = path.as_posix()
        check(not set(name) & set("'\r\n"), "invalid media path")
        listing.extend([f"file '{name}'", f"duration {frames/30:.9f}"])
    manifest, temp = tmp/"input.ffconcat", tmp/FILES[lang]
    manifest.write_bytes(("\n".join(listing)+"\n").encode())
    cmd = [*FF, "-f", "concat", "-safe", "0", "-auto_convert", "0", "-i", str(manifest),
           "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", str(tmp/"sound.pcm"),
           "-f", "ffmetadata", "-i", str(tmp/"chapters.txt"), "-map", "0:v:0", "-map", "1:a:0",
           "-map_metadata", "2", "-map_chapters", "2", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
           "-video_track_timescale", "15360", "-movie_timescale", "48000", "-movflags", "+faststart", str(temp)]
    subprocess.run(cmd, check=True, timeout=180)
    return temp


def read_picture(path):
    # Stream the body rather than keeping three decoded 2-GiB editions in memory.
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0:v:0",
           "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as reader:
        def grab(n):
            data = np.empty((n, 416*232*3//2), np.uint8)
            check(reader.stdout.readinto(memoryview(data).cast("B")) == data.nbytes, "truncated video")
            return data
        try:
            intro = grab(A)
            digest = hashlib.sha256()
            for i in range(0, draw.N, 120):
                data = grab(min(120, draw.N-i))
                digest.update(data)
            tail = grab(N-B)
            check(not reader.stdout.read(1) and reader.wait(timeout=60) == 0, "unexpected video tail")
        finally:
            if reader.poll() is None:
                reader.kill()
                reader.wait()
    return intro, digest.hexdigest().upper(), tail


def picture_test(path, folder, v, lang, vf):
    first, body, tail = read_picture(path)
    check(body == v["body"]["checks"]["none"]["decoded_sha256"], "decoded body drift")
    ref = v["catalog"]
    intro = story.rocket.render(ref[:A], vf, folder)
    changed = np.flatnonzero(np.any(ref[:A] != intro, axis=1))
    check(changed.tolist() == (list(range(33, 66)) if vf else []), "caption scope")
    signals = None
    if vf:
        band = story.rocket.band
        signals = story.grid.compare_pixels(band(ref[:A]), band(intro), band(first), v["cues"][lang], "ac5001", lang)
        check(not signals["weak"] and signals["visible"] == 33, "unreadable caption")
    stats = {}
    for label, expected, actual in [("intro", intro, first), ("comparison", ref[v["order"]], tail)]:
        q = draw.audit.fidelity.compare(expected, actual)
        check(q["collapsed"] == q["ambiguous"] == 0 and q["mean"] < .6 and q["peak"] < 1.3
              and q["yuv_mean"] < 1.6, f"image: {lang} {label} {q}")
        stats[label] = dict(source=sha(expected), decoded=sha(actual), **q)
    dwell = np.bincount(v["order"], minlength=codec.N)
    ratios = []
    for tick in range(int(dwell.max())):
        offset = v["location"][A:]-B+np.minimum(dwell[A:]-1, tick)
        back = np.concatenate([first, tail[offset]])
        pairs = codec.distinguish(ref, back, v["idx"])
        bad = [x for x in pairs if not x["retained"]]
        check(len(pairs) == 1681 and not bad, f"color contrast {lang} hold {tick}: {len(bad)} {bad[:3]}")
        ratios.append(dict(hold=tick, comparisons=len(pairs), min=min(x["signed_contrast"] for x in pairs),
                           max=max(x["signed_contrast"] for x in pairs)))
    return dict(body_decoded_sha256=body, captions=signals, contrast=ratios, **stats)


def audio_test(path, v):
    decoded = story.fx.audio(path)
    x, y = A*SPF, B*SPF
    # Only audio and the reference timeline use source frames, not the slow-motion clock.
    check(len(v["pcm"]) <= len(decoded) <= len(v["pcm"])+1024 and np.all(np.isfinite(decoded))
          and np.max(np.abs(decoded)) < 1, "AAC clipping or length")
    intro, pcm = decoded[:x], v["pcm"][:x]
    tracks = [dict(request=z["request"], sample=z["sample"],
                   score=guide.lag(intro, pcm, v["bank"][z["request"]], z["sample"]), lag_samples=0)
              for z in v["tracks"]]
    score = story.fx.similarity(pcm, intro, [v["chapters"][0]])
    blank = float(np.max(np.abs(decoded[y+1024:])))
    check(score > .98 and blank < .002 and len(tracks) == 2, "audio bleed or first cue mismatch")
    result = draw.sound_check(v["pcm"][x:y], decoded[x:y], v["segments"], v["people"])
    return dict(intro=score, onsets=tracks, body=result, comparison_silence_peak=blank,
                decoded_sha256=sha(decoded), mixed_peak=float(np.max(np.abs(decoded))),
                music_screen=edit.sound.screen(decoded, v["refs"]))


def edition(path, root, folder, v, lang, vf, prior):
    check(path.resolve(strict=True) == path and not path.is_symlink(), "redirected movie")
    qa = story.legacy.dual.probe(path, N)
    check(abs(qa["media"]["duration_seconds"]-N/30) < .001, "container end")
    config, pkts = packets(path)
    check(config == prior[0] and len(pkts) == N, "stream drift")
    qa["access_units"] = identical_packets(prior[1], pkts[A:B], A)
    qa["bookmarks"] = story.bookmarks(path, v["chapters"])
    intra = {p["pts"]//512 for p in pkts if "K" in p["flags"]}
    start, tail = sections(v)
    check({*start, *(k+B for k in tail), *(k+A for k in v["body"]["intra"])} <= intra, "missing keyframe")
    qa["picture"] = picture_test(path, folder, v, lang, vf)
    qa["sound"] = audio_test(path, v)
    row = dict(edition=lang, path=str(root/OUT/FILES[lang]), sha256=qa.pop("sha256"), **qa.pop("media"),
               bytes=path.stat().st_size, human_status=guide.HUMAN, automatic_qa="PASSED",
               audio_profile="no_bgm", publish_status=guide.STOP)
    return row, qa


def prepared_rows(root, pins):
    v = inputs(root, pins)
    prior = packets(v["original"])
    check(len(prior[1]) == draw.N and v["body"]["missing_name_references"] == 60 and
          not v["body"]["approved"], "prior review state")
    return v, prior


def write_editions(root, folder, create, pins, v, prior):
    media, checks, filters, sidecars = [], {}, {}, {}
    for lang, items in v["cues"].items():
        path = folder/f"ac5001__{lang}.srt"
        vf, digest = story.prepare(pins, folder, create and not path.exists(), "ac5001", {lang: items})
        filters.update(vf)
        sidecars.update(digest)
    with TemporaryDirectory(dir=root, prefix=".ac5001-collection-") as scratch:
        for lang in story.LANG:
            target, vf = folder/FILES[lang], filters.get(lang)
            build = create and not target.exists()
            print("encode and check" if build else "check", lang, flush=True)
            candidate = mux(Path(scratch), folder, lang, v, vf, prior[0]) if build else target
            item, qa = edition(candidate, root, folder, v, lang, vf, prior)
            if build:
                check(not target.exists(), "staging collision")
                candidate.rename(target)
            media.append(dict(family="ac5101", **item))
            checks[lang] = qa
            print("verified", lang, item["sha256"], flush=True)
    check(len({x["sha256"] for x in media}) == len({z["picture"]["intro"]["source"] for z in checks.values()}) == 3
          and len({z["aac"] for z in checks.values()}) == len({z["pts"]["pts_sha256"] for z in checks.values()}) ==
          len({z["picture"]["comparison"]["decoded"] for z in checks.values()}) ==
          len({z["access_units"] for z in checks.values()}) == 1 and not any(
              guide.watch.gate.history_hold(q["sha256"]) for q in media), "disagreement or withdrawal")
    return dict(schema="magia_draw_anthology_v450", title=TITLE, family="ac5101", families=["ac5001", "ac5101"],
                strict_no_bgm=True, automatic_qa="PASSED", runtime_exact=False, human_approved=False,
                publishable=False, exhaustive=False, frames=N, intro=A, body=draw.N, appendix=N-B,
                media=media, checks=checks, sidecars=sidecars, cues=v["cues"], chapters=v["chapters"],
                source_body=OLD, source_signatures=dict(v432=V432, v448=codec.V448, v449=V449),
                settings=dict(common=ENC, intro=protect(v, False), tail=protect(v, True), keys=sections(v),
                              video_body="stream copy; exact packet and decoded SHA", audio="AAC 256k from float PCM"),
                mix=dict(intro_gain=v["input_gain"], body_gain=v["body"]["mix"]["gain"],
                         se=56, voice=1, bgm=0, appended_audio="none", pcm_sha256=sha(v["pcm"]), uses=v["uses"]),
                limits=["editorial grouping, not a 36 x 45 mapping or session",
                        "one full intro pass plus each new phase once; not 36 full takes",
                        "unobserved slot activation, draw order, @CT1, @TG1 and @TG2 receiver",
                        "v432 first cycles only; 60 unmatched layer names not substituted",
                        "caption based on title call; end and translation editorial"])


def documents(pins, v, report):
    summary = dict(group=38, families=report["families"], frames=N, seconds=N/30,
                   selector_rows=36, distinct_phase_samples=609, visible_comparisons=len(v["samples"]),
                   joint_alignment_proven=False, prior_frames=draw.N, shifted_by=A,
                   chapter_count=len(v["chapters"]), unchanged_body=True, cards=45, samples=N*SPF,
                   first_watch="zh", upload=False, human_approved=False, review_only=True)
    shifted = rebase(v["segments"], ("start_frame", "end_frame_exclusive"), A)
    shifted = rebase(shifted, ("first_sample", "end_sample_exclusive"), A*SPF)
    docs = base.policy.outputs(summary, pins, EDITIONS=report["media"], CHAPTERS=v["chapters"],
        DRAW_ROUTES=v["routes"], DRAW_SEGMENTS=shifted, FLYING_MAP=v["table"], COMPARISONS=v["samples"],
        SOUND_SCOPE=v["terms"], SOURCE_OVERLAP=v["inventory"])
    docs[META] = history.json_bytes(report)
    docs.pop("SHA256SUMS.txt")
    hashes = {k: sha(v) for k, v in docs.items()}
    hashes.update(report["sidecars"])
    hashes.update({Path(x["path"]).name: x["sha256"] for x in report["media"]})
    docs["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items())).encode()
    return docs, hashes


def run(root, mode):
    final = root/OUT
    stage = root/(OUT+".staging")
    create = mode == "save" and not final.exists()
    pins = {}
    v, prior = prepared_rows(root, pins)
    print("inputs", len(v["table"]), "selector rows;", len(v["routes"]), "draw rows;",
          N, "frames;", len(v["pcm"]), "samples", flush=True)
    if mode == "dry-run":
        print("no files written", sha(v["pcm"]), prior[0])
        return
    if create:
        stage.mkdir(exist_ok=True)
    folder = stage if create else final
    check(folder.resolve(strict=True) == folder and not folder.is_symlink(), "redirected assembly")
    if create:
        allowed = set(FILES.values()) | {"ac5001__ja.srt", "ac5001__zh.srt"}
        check(all(p.is_file() and not p.is_symlink() and p.name in allowed for p in folder.iterdir()),
              "unexpected staging content")
    report = write_editions(root, folder, create, pins, v, prior)
    docs, hashes = documents(pins, v, report)
    if create:
        history.save(stage, docs)
        guide.readback(stage, docs, hashes)
        check(not final.exists(), "release race")
        stage.rename(final)
    guide.readback(final, docs, hashes)
    print(mode, sha(docs["SHA256SUMS.txt"]), "review only", final, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
