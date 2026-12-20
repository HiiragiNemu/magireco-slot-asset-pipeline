"""Refresh only the existing seven story digests from native pictures and sample-accurate cues."""
import argparse
from .numbered_story_policy import require_schedulable
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_story_clocks as audit
from .audit_final_media_history import check, file_sha256, sha

geo, history, grid, old, fx = audit.geo, audit.history, audit.grid, audit.old, audit.fx
prev = audit.previous
legacy, rocket, watch = prev.legacy, prev.rocket, prev.watch
V437 = "49892834D33AD0CCD1BF16E74A70BED744E1E6B3314F0CECB83C51B2EAA3C587"
OUT = "no_bgm_editions_v438_native416_story_clocks_20261214"
NAME = "REVIEW_v438_30groups.m3u8"
SPF = audit.SPF
LANG = prev.top.LANG
GROUPS = list(range(9, 16))
# Preserve the source string in PAGES. Only the audience subtitles select one page at a time.
TURN = {"8548": ("深月フェリシア：ぷはっ！", "深月菲莉希亚：噗哈！", 228),
        "8695": ("二葉さな：っ…", "二叶莎奈：……", 414)}
BREAK = {"2_mom_005": "魔法少女は", "3_ui_009": "なら", "4_kyo_003": "水で",
         "4_kyo_004": "稼げりゃ", "4_tky_007": "グリーフシード", "6_mam_004": "希望の先には",
         "6_mam_007": "振りまく", "7_nem_006": "ミュージアムで"}


def wrap(text, host, lang):
    lines = text.splitlines()
    if len(lines) == 3:
        if host.endswith("2_mom_004"):
            lines = [lines[0]+lines[1], lines[2]]
        else:
            lines = [lines[0], lines[1]+lines[2]]
    if max(map(len, lines)) > 18:
        key = host.split("story")[1]
        marks = BREAK if lang == "ja" else {"4_kyo_003": "可疑的水", "7_yac_002": "：", "7_yac_004": "："}
        check(key in marks, "unreviewed long caption")
        mark = marks[key]
        joined = "".join(lines)
        a, sep, b = joined.partition(mark)
        check(sep and b, "missing break")
        lines = [a+sep, b]
    check(1 <= len(lines) <= 2 and all(0 < len(z) <= 18 for z in lines) and
          "".join(lines) == text.replace("\n", ""), f"unsafe wrap: {host}, {lines}")
    return "\n".join(lines)


def captions(rows):
    result, cues = [], {"ja": [], "zh": []}
    for j, row in enumerate(rows):
        p = dict(row)
        req, host = p["request"], p["host"]
        start, end = int(p["first"]), int(p["end"])
        ja, zh = p["ja"], p["zh"]
        if req in TURN:
            ja, zh, edge = TURN[req]
            nxt = rows[j+1]
            check(nxt["host"] == host+"_01" and nxt["event"] == p["event"] and
                  not nxt["request"] and start < int(nxt["first"]) == edge < end <= 450 and
                  p["ja"].startswith(ja) and p["zh"].startswith(zh) and
                  nxt["ja"].startswith(p["ja"][len(ja):]), "unbound continuation")
            end = edge
        if req == "8691":
            check(zh == "纱奈。" and ja == "さナ", "unexpected name")
            zh = "莎奈。"
        if req == "9008":
            check(zh == "黑江：环同学！？", "relationship rule")
        first, last = int(p["base"])+start, int(p["base"])+end
        check((not result or result[-1]["end_frame_exclusive"] <= first) and first < last, "page overlap")
        page = dict(event=p["event"], host=host, parent_sha256=p["parent_sha256"], request=req,
                    start_frame=first, end_frame_exclusive=last, editorial_turn=req in TURN)
        for k, text in (("ja", ja), ("zh", zh)):
            page[k] = wrap(text, host, k)
            cues[k].append(dict(start_ms=first*1000//30, end_ms=last*1000//30, text=page[k]))
        result.append(page)
    return result, cues


def prepare(pins, folder, write, family, cues):
    font = Path("C:/Windows/Fonts/msyh.ttc")
    history.link(pins, font, "D79C55E68B1131EEA0CC1C47BE4F572D964F28C682E143DB2AD09C1E4CB07A3F")
    style = geo.pinned(pins, prev.TOOL/"subtitle_layout_profiles/project_approved_zh_video_subtitle_layout_416x232_v1.json",
                       "8F21374546B27361AB88DD8D61E646B60FE976B6E95FE0C94413E7646817B943")
    style = dict(style, font_size=18)
    filters, sidecars = {}, {}
    for lang, text in cues.items():
        path = folder/f"{family}__{lang}.srt"
        if write:
            check(not path.exists(), "unexpected sidecar")
            grid.cap.assert_srt_round_trip(path, text)
        check(not path.is_symlink() and grid.exits.parse_srt(path) == text, "altered captions")
        sidecars[path.name] = file_sha256(path)
        vf = grid.cap.subtitle_filter(style, srt_path=path.name, fonts_dir=font.parent.as_posix().replace(":", "\\:"))
        filters[lang] = "settb=1/30000,setpts=N*1000+1,"+vf+",settb=1/30,setpts=N"
    return filters, sidecars


def source(row, packs):
    kind, index = row["identity"].split(":")
    path, offsets = packs[kind]
    media = old.audit.overlay.media
    a, b = media.cri.slice_bounds(offsets, int(index))
    check(str(path) == row["pack"] and (a, b-a) == (int(row["offset"]), int(row["size"])), "pack slice")
    with path.open("rb") as stream:
        stream.seek(a)
        raw = stream.read(b-a)
    check(sha(raw) == row["raw_sha256"], "native source altered")
    shape = int(row["frames"]), legacy.Y*3//2
    alpha = np.frombuffer(media.decode(raw, "0:v:1", "yuv420p"), "u1").reshape(shape)
    check(alpha[:, :legacy.Y].min() == int(row["alpha_min"]) == 255, "needs compositing")
    del alpha
    data = np.frombuffer(media.decode(raw, fmt="yuv420p"), "u1").reshape(shape)
    check(sha(data) == row["yuv_sha256"], "decoder drift")
    return legacy.flip(data, 416, 232)


def picture(sources, edits, packs):
    film = np.empty((edits[-1]["end_frame_exclusive"], legacy.Y*3//2), "u1")
    for cut in edits:
        records = [row for row in sources if row["event"] == cut["event"]]
        n, a, b = cut["source_first"], cut["start_frame"], cut["end_frame_exclusive"]
        check([int(x["first"])-n for x in records] == ([0, 450, 1500] if cut["removed_frames"] else [0]),
              "missing raw source")
        cursor = a
        for rec in records:
            data = source(rec, packs)
            pos = a+int(rec["first"])-n
            kept = min(b-pos, len(data))
            check(pos == cursor and kept > 0, "missing portion")
            cursor += kept
            film[pos:pos+kept] = data[:kept]
            if kept < len(data):
                check(len(data)-kept == cut["removed_frames"] and
                      np.array_equal(data[kept:], film[b-1050:b-1050+len(data)-kept]) and
                      not np.array_equal(data[kept-1], film[b-1051]), "not a maximal identical suffix")
            del data
        check(pos+kept == b, "missing tail")
    return film


def mix(ctx, edits, pins, rows):
    pcm = np.zeros((edits[-1]["end_frame_exclusive"]*SPF, 2), "<f4")
    events, tracks = [], []
    for ch in edits[:2]:
        stems = list(audit.recordings(ctx, ch, pins))
        events.append(stems)
        for row, y in stems:
            ref = rows[len(tracks)]
            check(all(ref[k] == str(z) for k, z in row.items()), "changed audio provenance")
            tracks.append(row)
            pcm[row["sample"]:row["end_sample"]] += y
        end = ch["end_frame_exclusive"]*SPF
        check(not pcm[end-SPF:end].any(), "sound at cut")
    peak = float(np.abs(pcm).max())
    check(np.isfinite(peak) and peak > 0 and len(tracks) == len(rows) and not pcm[-30*SPF:].any(), "mix")
    gain = .8/peak
    pcm *= gain
    return pcm, events, tracks, gain


def metadata(edits):
    lines = [";FFMETADATA1"]
    chapters = []
    for ch, title in zip(edits, ("上篇", "下篇", "结尾画面"), strict=True):
        first, end = ch["start_frame"], ch["end_frame_exclusive"]
        label = title+" "+ch["event"]
        chapters.append(dict(ch, title=label))
        lines.extend(["[CHAPTER]", "TIMEBASE=1/30", f"START={first}", f"END={end}", "title="+label])
    return ("\n".join(lines)+"\n").encode(), chapters


def bookmarks(path, chapters):
    raw = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_chapters",
                                   "-show_entries", "stream=time_base:packet=pts,flags", "-of", "json", str(path)])
    doc = json.loads(raw)
    tick = Fraction(doc["streams"][0]["time_base"])
    keys = {p["pts"]*tick*30 for p in doc["packets"] if "K" in p["flags"]}
    for ch, obs in zip(chapters, doc["chapters"], strict=True):
        check(ch["start_frame"] in keys and obs["tags"]["title"] == ch["title"], "chapter key")
        for k, j in (("start", "start_frame"), ("end", "end_frame_exclusive")):
            check(abs(Fraction(obs["time_base"])*obs[k]-Fraction(ch[j], 30)) <= Fraction(1, 2000),
                  "chapter time")
    return doc["chapters"]


def check_pcm(events, pcm, decoded, edits, refs):
    report = [dict(request=x["request"], **audit.measure(decoded, x, y, False, stems[1:]))
              for stems in events for x, y in stems]
    peak = float(np.abs(decoded).max())
    score = fx.similarity(pcm, decoded, edits)
    check(peak < 1 and score > .98, "changed mix")
    return dict(peak=peak, similarity=score, timing=report, bgm=audit.story.screen(decoded, refs))


def quality(film, expected, decoded):
    # Include joins; a single lost transition must not be averaged away.
    chunks = []
    for j in range(0, len(film), 480):
        start, end = max(0, j-1), min(len(film), j+480)
        score = prev.audit.fidelity.compare(expected[start:end], decoded[start:end])
        lost = prev.audit.lost(film[start:end], decoded[start:end], start)
        check(not lost and not score["collapsed"] and not score["ambiguous"] and score["mean"] < .6 and
              score["peak"] < 1.3 and score["yuv_mean"] < 1.6, f"frame mismatch {start}: {score}, {lost[:8]}")
        chunks.append(dict(start=start, end=end, **score))
    return chunks


def edition(path, final, create, lang, film, expected, cues, family, chapters, tmp):
    if create:
        times = ",".join(f"{x['start_frame']/30:.9f}" for x in chapters)
        cmd = [*rocket.READ, "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", str(tmp/"mix.pcm"),
               "-f", "ffmetadata", "-i", str(tmp/"markers.txt"), "-map", "0:v:0", "-map", "1:a:0",
               "-map_metadata", "2", "-map_chapters", "2", "-vf", "setsar=1", "-force_key_frames", times,
               *prev.OPTIONS, str(path)]
        subprocess.run(cmd, input=memoryview(expected).cast("B"), check=True, timeout=300)
    check(path.is_file() and not path.is_symlink() and path.resolve() == path, "invalid edition")
    qa = legacy.dual.probe(path, len(film))
    row = dict(family=family, edition=lang, path=str(final/path.name), sha256=qa.pop("sha256"), **qa.pop("media"),
               bytes=path.stat().st_size, human_status=prev.HUMAN, automatic_qa="PASSED",
               audio_profile="no_bgm", publish_status=prev.STOP)
    qa["chapters"] = bookmarks(path, chapters)
    decoded = legacy.decode(path, len(film))
    qa.update(source=sha(expected), decoded=sha(decoded), fidelity=quality(film, expected, decoded))
    if lang in cues:
        qa["signals"] = grid.compare_pixels(rocket.band(film), rocket.band(expected), rocket.band(decoded),
                                            cues[lang], family, lang)
        check(not qa["signals"]["weak"], str(qa["signals"]["weak"][:2]))
    print(family, lang, row["sha256"], flush=True)
    return row, qa


def revision(root, dest, create, pins, data, ctx, q, packs, refs):
    family = q["family"]
    final = root/OUT/family
    old_record, table = audit.current(q, pins, ctx)
    edits = old_record["edit"]
    rows = [r for r in data["sources"] if r["family"] == family]
    check(len(rows) == 7 and len(edits) == 3, "incomplete story")
    film = picture(rows, edits, packs)
    # The old visual is a diagnostic only, never encoded into a new video.
    baseline = legacy.decode(table["none"]["path"], len(film))
    old_quality = prev.audit.fidelity.compare(film, baseline)
    del baseline
    pages, cues = captions([r for r in data["pages"] if r["event"].startswith(family+"_")])
    pcm, events, tracks, gain = mix(ctx, edits, pins, [r for r in data["sounds"] if r["event"].startswith(family+"_")])
    meta, chapters = metadata(edits)
    check(all(ch["start_frame"] <= p["start_frame"] < p["end_frame_exclusive"] <= ch["start_frame"]+450
              for p in pages for ch in chapters if ch["event"] == p["event"]), "page outside dialogue shot")
    title = q["title"].replace("菲利希亚", "菲莉希亚").replace("纱奈", "莎奈").replace("全视频完整合集", "两篇剧情合集")
    check(title.endswith("_"+family) and Path(title).name == title, "unsafe name")
    checks, media, original_pcm, audio = {}, [], sha(pcm), None
    with TemporaryDirectory(dir=root, prefix="story_clock_work_") as td:
        tmp = Path(td)
        folder = dest or tmp
        filters, sides = prepare(pins, folder, create or not dest, family, cues)
        if create:
            pcm.tofile(tmp/"mix.pcm")
            (tmp/"markers.txt").write_bytes(meta)
            check(file_sha256(tmp/"mix.pcm") == original_pcm, "temporary mix")
        for lang in LANG:
            expected = rocket.render(film, filters.get(lang), folder)
            if dest is not None:
                path = dest/(title+"__"+lang+".mp4")
                row, qa = edition(path, final, create, lang, film, expected, cues, family, chapters, tmp)
                media.append(row)
                checks[lang] = qa
                if lang == "none":
                    audio = check_pcm(events, pcm, fx.audio(path), edits, refs)
            elif lang in cues:
                stats = grid.compare_pixels(rocket.band(film), rocket.band(expected), rocket.band(expected),
                                            cues[lang], family, lang)
                check(not stats["weak"], f"low signal {stats['weak'][:2]}")
            del expected
    if dest is None:
        print("preflight", family, len(pages), len(tracks), sha(film), original_pcm, flush=True)
        return
    check(len({x["sha256"] for x in media}) == len({x["source"] for x in checks.values()}) == 3 and
          len({x["aac"] for x in checks.values()}) == len({x["pts"]["pts_sha256"] for x in checks.values()}) == 1 and
          checks["ja"]["signals"]["visible"] == checks["zh"]["signals"]["visible"] ==
          sum(x["end_frame_exclusive"]-x["start_frame"] for x in pages), "edition drift")
    report = dict(schema="native416_story_clocks_v438", family=family, title=title, content_type="story",
                  status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", human_approved=False, publishable=False,
                  runtime_exact=False, source_media_modified=False, strict_no_bgm=True, audio_profile="no_bgm",
                  scope="same editorial cut as v340; not a natural session or a claim of exhaustive selectors",
                  replaces=q["sha256"], old_proof=q["evidence_sha256"], old_none_quality=old_quality,
                  timing_audit=V437, sources=rows, media=media, chapters=chapters, pages=pages,
                  sidecars=sides, tracks=tracks, pcm=original_pcm, gain=gain, audio=audio, checks=checks,
                  frames=len(film), removed_frames=5130-len(film), options=prev.OPTIONS,
                  encoder=subprocess.check_output(["ffmpeg", "-version"]).decode().splitlines()[0])
    payload = {"PRODUCTION_VERIFICATION.json": history.json_bytes(report)}
    if create:
        history.save(dest, payload)
    check((dest/"PRODUCTION_VERIFICATION.json").read_bytes() == payload["PRODUCTION_VERIFICATION.json"] and
          {x.name for x in dest.iterdir()} == set(payload) | set(sides) | {Path(z["path"]).name for z in media},
          "changed output")
    return report, sha(payload["PRODUCTION_VERIFICATION.json"])


def baseline(root, pins):
    sounds, pages = geo.readback(root, pins, audit.OUT, V437, ["SOUNDS.csv", "PAGES.csv"])
    sources, = geo.readback(root, pins, old.audit.OUT, audit.story.V339, ["SOURCES.csv"])
    ctx = audit.scope(root, pins)
    packs = old.audit.overlay.containers(pins)
    refs = audit.story.templates(root, pins)
    return dict(sounds=sounds, pages=pages, sources=sources), ctx, packs, refs


def one(root, family, mode):
    if mode == "save":
        require_schedulable(family)
    check(family in audit.FAMILIES and mode in ("save", "verify", "preflight"), "uncertified family")
    pins = {}
    data, ctx, packs, refs = baseline(root, pins)
    q, = [q for q in ctx["groups"] if q["family"] == family]
    if mode == "preflight":
        return revision(root, None, False, pins, data, ctx, q, packs, refs)
    base = root/OUT
    if mode == "save":
        base.mkdir(exist_ok=True)
    check(base.resolve(strict=True) == base, "redirected destination")
    final = base/family
    if mode == "save" and not final.exists():
        with TemporaryDirectory(dir=root, prefix="story_clocks_") as td:
            temp = Path(td)/family
            temp.mkdir()
            report, digest = revision(root, temp, True, pins, data, ctx, q, packs, refs)
            check(not final.exists(), "concurrent revision")
            temp.rename(final)
    else:
        check(final.resolve(strict=True) == final, "redirected product")
        report, digest = revision(root, final, False, pins, data, ctx, q, packs, refs)
    check(file_sha256(final/"PRODUCTION_VERIFICATION.json") == digest and
          all(file_sha256(Path(m["path"])) == m["sha256"] for m in report["media"]), "readback drift")
    print(family, digest, flush=True)
    return report, digest, pins


def replace_row(row, report, digest):
    f = row["family"]
    group = int(row["group"])
    check(f in audit.FAMILIES and audit.FAMILIES.index(f)+9 == group and report["family"] == f and
          report["replaces"] == row["sha256"] and report["old_proof"] == row["evidence_sha256"] and
          report["frames"] == int(row["frame_count"]) == old.SIZES[f] and
          report["human_approved"] is False and report["publishable"] is False and report["strict_no_bgm"] and
          row["edition"] == "zh" and row["content_type"] == "story", "replacement scope")
    media = geo.keyed(report["media"], "edition")
    check(set(media) == set(LANG) and all(x["automatic_qa"] == "PASSED" and x["family"] == f and
          x["human_status"] == prev.HUMAN and x["publish_status"] == prev.STOP and x["audio_profile"] == "no_bgm"
          and x["frame_count"] == report["frames"] for x in media.values()), "language or status drift")
    m = media["zh"]
    check(m["sha256"] != row["sha256"], "not a revision")
    new = dict(row, group=group, title=report["title"], review_group_id=f+"_story_clocks_v438",
               evidence_path=str(Path(m["path"]).parent/"PRODUCTION_VERIFICATION.json"), evidence_sha256=digest,
               review_file=m["path"], source_file=m["path"], link_mode="index_only", samefile=True,
               fps=m["frame_rate"])
    for k in new.keys() & m.keys():
        new[k] = m[k]
    change = dict(group=group, family=f, old_path=row["review_file"], old_sha256=row["sha256"],
                  replacement=new["review_file"], sha256=new["sha256"], frame_delta=0,
                  reason="SAMPLE_CLOCK_AND_SINGLE_PAGE_SUBTITLES", approval=False, publish=False)
    return new, change


def inventory(rows, families, held, revisions, before):
    by_family = geo.keyed(rows, "family")
    exclude = {x["sha256"] for x in held} | {x["old_sha256"] for x in revisions}
    check([x["group"] for x in rows] == sorted(set(range(1, 41))-watch.HOLD) and len(rows) == 30 and
          len({x["sha256"] for x in rows}) == 30 and sum(int(x["frame_count"]) for x in rows) == 102446 and
          len(held) == 30 and len(revisions) == 14 and {int(x["group"]) for x in held} == watch.HOLD and
          all(x["sha256"] not in exclude and not watch.gate.history_hold(x["sha256"]) and
              x["human_status"] == prev.HUMAN and x["publish_status"] == prev.STOP and
              x["automatic_qa"] == "PASSED" and
              x["audio_profile"] == ("silent" if x["edition"] == "material" else "no_bgm") for x in rows),
          "queue drift")
    check(len(geo.keyed(families, "family")) == 116 and
          {x["family"] for x in families if x["status"].startswith("FIRST_WATCH")} == set(by_family) and
          Counter(x["status"] for x in families) == before["native416_families"], "changed eligibility")
    result = []
    for x in families:
        f = x["family"]
        if f in by_family:
            y = by_family[f]
            if f in audit.FAMILIES:
                change, = [z for z in revisions if z["family"] == f]
                check(x["sha256"] == change["old_sha256"] and x["path"] == change["old_path"], "stale baseline")
                x = dict(x, path=y["review_file"], sha256=y["sha256"])
            check(x["path"] == y["review_file"] and x["sha256"] == y["sha256"] and
                  x["human_approved"] == x["publish"] == "False", "family drift")
        result.append(x)
    return result


def compose(root, results):
    pins = {}
    old_rows, held, rev, families, before = geo.readback(root, pins, prev.OUT, audit.vorbis.V435,
        ["FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv", "FAMILY_SCOPE.csv", "SUMMARY.json"])
    hub = root/watch.hub.HUB
    first = [dict(x, group=int(x["group"])) for x in old_rows]
    history.link(pins, hub/prev.NAME, before["sha256"])
    check(watch.hub.playlist(first) == (hub/prev.NAME).read_bytes() and set(results) == set(audit.FAMILIES),
          "previous queue or replacement roster")
    hashes, rows, media, clocks, comparisons = {}, [], [], [], []
    for row in first:
        history.link(pins, Path(row["review_file"]), row["sha256"])
        history.link(pins, Path(row["evidence_path"]), row["evidence_sha256"])
        f = row["family"]
        if f in results:
            report, digest, deps = results[f]
            check(all(pins[k] == deps[k] for k in pins.keys() & deps.keys()), "dependency drift")
            pins.update(deps)
            row, change = replace_row(row, report, digest)
            rev.append(change)
            hashes[f+"/PRODUCTION_VERIFICATION.json"] = digest
            hashes.update({f+"/"+k: z for k, z in report["sidecars"].items()})
            for m in report["media"]:
                media.append(m)
                hashes[f+"/"+Path(m["path"]).name] = m["sha256"]
            checks = report["checks"]["none"]
            fidelity = checks["fidelity"]
            audio = report["audio"]
            old_score = report["old_none_quality"]
            error = sum(x["yuv_mean"]*(x["end"]-x["start"]) for x in fidelity)
            frames = sum(x["end"]-x["start"] for x in fidelity)
            check(error/frames < old_score["yuv_mean"], "no visual improvement")
            comparisons.append(dict(family=f, frames=report["frames"], pages=len(report["pages"]),
                old_yuv_mae=old_score["yuv_mean"], new_yuv_mae_including_check_overlaps=round(error/frames, 6),
                old_collapsed=old_score["collapsed"], old_ambiguous=old_score["ambiguous"],
                new_collapsed=sum(x["collapsed"] for x in fidelity), new_ambiguous=sum(x["ambiguous"] for x in fidelity),
                min_mix_similarity=audio["similarity"], decoded_peak=audio["peak"], remove=report["removed_frames"]))
            clocks.extend(dict(family=f, **x) for x in audio["timing"])
        rows.append(row)
    items = inventory(rows, families, held, rev, before)
    check(len(media) == len({x["sha256"] for x in media}) == 21 and len(hashes) == 42 and
          sum(x["pages"] for x in comparisons) == 66 and sum(x["remove"] for x in comparisons) == 9463 and
          len(clocks) == 69 and all(x["lag"] == 0 for x in clocks), "coverage")
    data = watch.hub.playlist(rows)
    summary = dict(before, playlist=str(hub/NAME), sha256=sha(data), previous_playlist=prev.NAME,
                   changed_from_v435=GROUPS, changed_from_v23=sorted(before["changed_from_v23"]+GROUPS),
                   editions_replaced=21, reviewed_groups_changed=7, new_groups=0, rechecked_clocks=69,
                   lag_samples=0, removed_overlap_pairs=2, total_rebuilt_frames=26447,
                   prior_files_changed=0, human_approved=False, upload=False)
    out = legacy.br.speech.previous.policy.outputs(summary, pins, FIRST_WATCH=rows, REVISIONS=rev, HOLDS=held,
        FAMILY_SCOPE=items, EDITIONS=media, CLOCKS=clocks, COMPARISONS=comparisons)
    hashes.update({k: sha(v) for k, v in out.items() if k != "SHA256SUMS.txt"})
    out["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items())).encode("utf8")
    return out, hashes, rows, data


def run(root, mode):
    from concurrent.futures import ThreadPoolExecutor
    if mode == "save":
        for family in audit.FAMILIES:
            require_schedulable(family)
    hub, dest = root/watch.hub.HUB, root/OUT
    check(hub.resolve(strict=True).parent == root and (hub/"CURRENT_REVIEW").resolve(strict=True) ==
          (hub/"releases"/watch.hub.RELEASE).resolve(strict=True), "unexpected review root")
    with ThreadPoolExecutor(max_workers=3) as pool:
        work = {f: pool.submit(one, root, f, mode) for f in audit.FAMILIES}
        results = {f: job.result() for f, job in work.items()}
    if mode == "preflight":
        return
    out, hashes, rows, data = compose(root, results)
    check(all(file_sha256(dest/k) == h for k, h in hashes.items() if k not in out), "pre-publication mismatch")
    if mode == "save":
        history.save(dest, out)
    check(set(p.name for p in dest.iterdir()) == set(out) | set(results) and
          all((dest/k).read_bytes() == b for k, b in out.items()) and
          all(file_sha256(Path(x["review_file"])) == x["sha256"] and
              file_sha256(Path(x["evidence_path"])) == x["evidence_sha256"] for x in rows), "index readback")
    path = hub/NAME
    if mode == "save":
        watch.publish(path, data)
    check(not path.is_symlink() and path.read_bytes() == data, "playlist changed")
    print(path, sha(data), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    parser.add_argument("--family", choices=audit.FAMILIES, help="Single family checkpoint only; no playlist.")
    args = parser.parse_args()
    if args.family:
        one(args.root.resolve(strict=True), args.family, args.mode)
    else:
        run(args.root.resolve(strict=True), args.mode)
