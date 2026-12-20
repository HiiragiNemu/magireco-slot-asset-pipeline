"""Review-only, chaptered ac7108 story edit. Preserve ac7109 as a single inventory family."""
import argparse
from .numbered_story_policy import require_schedulable
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac7108_story_coverage as base
from . import build_ac0931_six_intros as intro
from . import build_ac5101_transformation_collection as previous
from .audit_final_media_history import check, file_sha256, sha

geo, history, audit = base.geo, base.history, base.audit
watch, grid, legacy, rocket, top = intro.watch, intro.grid, intro.legacy, intro.rocket, intro.top
HUMAN, STOP = intro.HUMAN, intro.STOP
TOOL = base.card.six.TOOL
V422 = "C00F81CCC96D4AFA6FC8334E5AC42ACDFF7DEDD1E04381E4D2584B38C0EA8E4F"
V426 = "5C415001FB1F1BB1262EE70CEBEFDFB9FA963BD5D791C51AD7E6A2A7D6DF4A34"
OUT = "native416_ac7108_story_review_v427_20261214"
NAME = "REVIEW_v427_29groups.m3u8"
TITLE = "焰的时间停止与鹤乃的异变（双章合集）_ac7108-ac7109"
FAMILY = "ac7109"
FILES = {k: TITLE+"__"+k+".mp4" for k in top.LANG}
TEXT = TOOL/"translations/ac7108_story9_review_v427.json"
TEXT_SHA = "AFE994CE75F97279CC069443F9EB5F30691726B1BAC3D2CE59D397AF1A3B731D"
REQUESTS = ("9168", "9169", "9170", "9171", "9172", "9173", "9184", "9185", "9186", "9187")
TITLES = ("01 时间停止失效", "02 鹤乃的异变", "03 结果")
EDGES = (0, 450, 1500, 2009, 2459, 3509, 3982, 4012)
# At uniform CRF 15 decoded frames 2285 and 2286 became identical in NONE.
# Protect just that transition, without adding a chapter or altering the clock.
INTRA = sorted(set(EDGES[:-1]) | {2286})
OPTIONS = ["-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "slow", "-crf", "15",
           "-x264-params", "zones=2272,2303,q=5",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movie_timescale", "48000",
           "-video_track_timescale", "15360", "-movflags", "+faststart"]


def windows(plan, registry, chapters, tracks):
    voices = [x for x in tracks if x["bus"] == "VOICE"]
    check(plan["status"] == "DRAFT_NOT_OWNER_APPROVED" and plan["scope"] == "ac7108 -> ac7109 story9 only"
          and plan["clock"] == "parent_visible_span" and len(plan["pages"]) == 10 and
          tuple(x["request"] for x in voices) == REQUESTS, "bad caption contract")
    check(len(tracks) == 12 and [x["request"] for x in tracks if x["bus"] == "SE"] == ["10281", "10282"],
          "unexpected request set")
    pages, cues, last = [], {"ja": [], "zh": []}, 0
    for i, (item, x) in enumerate(zip(plan["pages"], voices, strict=True)):
        ch = chapters[int(i >= 6)]
        a, b = x["caption_first"], x["caption_end"]
        check(all(item[k] == x[k] for k in ("speaker", "request", "text", "sha256")) and
              ch["event"] == x["event"] and ch["cut_sha256"] == x["cut_sha256"], "unbound line")
        check(last <= a < b <= ch["start_frame"]+450 and a == x["frame"] ==
              ch["start_frame"]+x["local_frame"] and a*base.SPF == x["sample"], "bad parent clock")
        last = b
        page = dict(request=x["request"], event=x["event"], start_frame=a, end_frame_exclusive=b,
                    host_sha256=x["host_sha256"], recording_sha256=x["sha256"], approved=False)
        for lang, line in (("ja", item["text"].replace(" | ", "")), ("zh", item["zh"])):
            name = registry[item["speaker"]][lang]
            # Keep an intentional break in the longer question; do not split a name.
            if lang == "ja" and item["request"] == "9172":
                line = item["text"].replace(" | ", "\n")
            label = name+"："+line
            check(name and line.strip() and 1 <= len(label.split("\n")) <= 2 and
                  all(0 < len(z) <= 20 for z in label.split("\n")), "bad caption text")
            cues[lang].append(dict(start_ms=a*1000//30, end_ms=b*1000//30, text=label))
            page[lang] = label
        pages.append(page)
    return cues, pages


def prepare(pins, folder, write, chapters, tracks):
    registry = geo.pinned(pins, TOOL/"speaker_display_registry_v1.json", previous.REGISTRY)
    plan = geo.pinned(pins, TEXT, TEXT_SHA)
    cues, pages = windows(plan, registry["speakers"], chapters, tracks)
    font = Path("C:/Windows/Fonts/msyh.ttc")
    history.link(pins, font, "D79C55E68B1131EEA0CC1C47BE4F572D964F28C682E143DB2AD09C1E4CB07A3F")
    style = geo.pinned(pins, TOOL/"subtitle_layout_profiles/project_approved_zh_video_subtitle_layout_416x232_v1.json",
                       "8F21374546B27361AB88DD8D61E646B60FE976B6E95FE0C94413E7646817B943")
    style = dict(style, font_size=18)
    filters, sidecars = {}, {}
    for lang, text in cues.items():
        path = folder/f"ac7108__{lang}.srt"
        if write:
            grid.cap.assert_srt_round_trip(path, text)
        check(not path.is_symlink() and grid.exits.parse_srt(path) == text, "altered captions")
        sidecars[path.name] = file_sha256(path)
        vf = grid.cap.subtitle_filter(style, srt_path=path.name, fonts_dir=font.parent.as_posix().replace(":", "\\:"))
        filters[lang] = "settb=1/30000,setpts=N*1000+1,"+vf+",settb=1/30,setpts=N"
    return cues, filters, dict(pages=pages, sidecars=sidecars, approved=False, windows="parent_visible_span",
                               review_layout=style)


def chapter_index(records):
    meta = [";FFMETADATA1"]
    chapters = []
    check(tuple(x["event"] for x in records) == base.EVENTS, "event order")
    for x, title, a, b in zip(records, TITLES, (0, 2009, 3982), (2009, 3982, 4012), strict=True):
        check((x["start_frame"], x["end_frame_exclusive"]) == (a, b), "chapter bounds")
        chapters.append(dict(x, title=title))
        meta.extend(["[CHAPTER]", "TIMEBASE=1/30", f"START={a}", f"END={b}", "title="+title])
    return ("\n".join(meta)+"\n").encode(), chapters


def check_index(chapters, result, keyframes):
    check(len(result) == len(chapters) == 3, "missing bookmarks")
    for x, obs in zip(chapters, result, strict=True):
        tick = Fraction(obs["time_base"])
        check(obs["tags"]["title"] == x["title"] and x["start_frame"] in keyframes, "wrong title or seek point")
        for k, j in (("start", "start_frame"), ("end", "end_frame_exclusive")):
            check(abs(tick*obs[k]-Fraction(x[j], 30)) <= Fraction(1, 2000), "bookmark drift")


def bookmarks(path, chapters):
    raw = subprocess.check_output(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", str(path)])
    result = json.loads(raw)["chapters"]
    blob = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                    "stream=time_base:packet=pts,flags", "-of", "json", str(path)])
    view = json.loads(blob)
    tick = Fraction(view["streams"][0]["time_base"])
    keys = {p["pts"]*tick*30 for p in view["packets"] if "K" in p["flags"]}
    check_index(chapters, result, keys)
    return result


def fidelity(film, expected, decoded):
    checks = []
    for i, j in zip(EDGES[:-1], EDGES[1:], strict=True):
        # Include the preceding frame, so a lost transition across source files fails too.
        a = max(0, i-1)
        stats = audit.fidelity.compare(expected[a:j], decoded[a:j])
        lost = audit.lost(film[a:j], decoded[a:j], a)
        checks.append(dict(start_frame=a, end_frame_exclusive=j, lost=lost, **stats))
    failed = [x for x in checks if x["lost"] or x["ambiguous"] or x["collapsed"] or
              x["mean"] >= .6 or x["peak"] >= 1.3 or x["yuv_mean"] >= 1.6]
    check(not failed, f"changed frames: {failed}")
    return checks


def edition(dest, create, root, film, expected, cues, lang, pcm, chapters, sound, meta, refs, voices):
    path = dest/FILES[lang]
    if create:
        times = ",".join(f"{i/30:.9f}" for i in INTRA)
        cmd = [*rocket.READ, "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", str(sound),
               "-f", "ffmetadata", "-i", str(meta), "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "2",
               "-map_chapters", "2", "-vf", "setsar=1", "-force_key_frames", times, *OPTIONS, str(path)]
        subprocess.run(cmd, input=memoryview(expected).cast("B"), check=True, timeout=240)
    check(path.is_file() and not path.is_symlink() and path.resolve().parent == dest.resolve(), "wrong media path")
    qa = legacy.dual.probe(path, base.N)
    row = dict(edition=lang, path=str(root/OUT/path.name), sha256=qa.pop("sha256"), **qa.pop("media"),
               bytes=path.stat().st_size, human_status=HUMAN, automatic_qa="PASSED",
               audio_profile="no_bgm", publish_status=STOP)
    decoded = legacy.decode(path, base.N)
    wave = base.alias.fx.audio(path)
    voice_windows = [dict(start_frame=t["frame"], end_frame_exclusive=(t["end_sample"]+base.SPF-1)//base.SPF)
                     for t in voices]
    qa.update(audio_similarity=base.alias.fx.similarity(pcm, wave, chapters), peak=float(np.abs(wave).max()),
              min_voice_mix=base.alias.fx.similarity(pcm, wave, voice_windows), bookmarks=bookmarks(path, chapters),
              source=sha(expected), decoded=sha(decoded), fidelity=fidelity(film, expected, decoded),
              bgm_screen=base.screen(wave, refs))
    check(qa["peak"] < 1 and qa["audio_similarity"] > .98 and qa["min_voice_mix"] > .98 and
          abs(row["duration_seconds"]-base.N/30) < .001, "mix quality")
    if lang in cues:
        signals = grid.compare_pixels(rocket.band(film), rocket.band(expected), rocket.band(decoded),
                                      cues[lang], "ac7108", lang)
        check(not signals["weak"], f"weak subtitle edge: {signals['weak'][:2]}")
        qa["signals"] = signals
    print(lang, row["sha256"], qa["audio_similarity"], qa["min_voice_mix"], flush=True)
    return row, qa


def append_group(queue, held, revisions, replacement, evidence, digest):
    check(replacement["edition"] == "zh" and replacement["audio_profile"] == "no_bgm" and
          replacement["human_status"] == HUMAN and replacement["publish_status"] == STOP and
          replacement["automatic_qa"] == "PASSED" and replacement["frame_count"] == base.N, "review only")
    row = dict(group=39, review_group_id="ac7108_story9_native416_v427", family=FAMILY, title=TITLE,
               content_type="story", event_container_count=3, unique_complete_presentation_count=3,
               edition="zh", primary_review=True, evidence_path=str(evidence), evidence_sha256=digest,
               review_file=replacement["path"], source_file=replacement["path"], link_mode="index_only",
               samefile=True, fps=replacement["frame_rate"])
    for k in queue[0].keys()-row.keys():
        row[k] = replacement[k]
    rows = [*queue, row]
    exclude = {x["sha256"] for x in held} | {x["old_sha256"] for x in revisions}
    check(len(held) == 30 and {int(x["group"]) for x in held} == watch.HOLD and
          len({x["sha256"] for x in rows}) == len({x["family"] for x in rows}) == 29 and
          [x["group"] for x in rows] == sorted(set(range(1, 40))-watch.HOLD) and
          sum(int(x["frame_count"]) for x in rows) == 86697+base.N and
          all(x["sha256"] not in exclude and not watch.gate.history_hold(x["sha256"]) and
              x["human_status"] == HUMAN and x["automatic_qa"] == "PASSED" and x["publish_status"] == STOP and
              x["audio_profile"] == ("silent" if x["edition"] == "material" else "no_bgm") for x in rows),
          "queue drift")
    return rows


def inventory(families, rows, held):
    by_family = geo.keyed(rows, "family")
    withdrawn = {x["family"] for x in held}
    old = {x["family"] for x in families if x["status"] in ("FIRST_WATCH", "FIRST_WATCH_TRANSFORMATIONS_ONLY")}
    check(len(families) == len(geo.keyed(families, "family")) == 116 and
          old == set(by_family)-{FAMILY} and not withdrawn.intersection(by_family) and
          withdrawn == {x["family"] for x in families if x["status"] == "HOLD"} and
          FAMILY in by_family and len(old) == 28, "incorrect baseline")
    items = []
    for x in families:
        f = x["family"]
        if f == FAMILY:
            check(x["status"] == "AUDIENCE_CODE_AUDIT" and not x["path"] and not x["sha256"], "scope drift")
            x = dict(x, status="FIRST_WATCH", path=by_family[f]["review_file"],
                     sha256=by_family[f]["sha256"])
        if f in by_family:
            check(x["path"] == by_family[f]["review_file"] and x["sha256"] == by_family[f]["sha256"] and
                  x["human_approved"] == x["publish"] == "False", "review source drift")
        items.append(x)
    counts = Counter(x["status"] for x in items)
    check(counts == dict(FIRST_WATCH=28, FIRST_WATCH_TRANSFORMATIONS_ONLY=1, HOLD=10, CLASSIFICATION_PENDING=18,
                         AUDIENCE_CODE_AUDIT=54, QUARANTINED=5), "changed coverage")
    return items, counts


def build(root, dest, create):
    raw, film, pcm, records, tracks, spans, baseline = base.build(root)
    pins = {}
    check(sha(raw["SHA256SUMS.txt"]) == V426 and baseline["asset_owner"] == FAMILY and
          not baseline["runtime_exact"] and baseline["bgm"] == 0 and baseline["static_parent_keys"] == 10 and
          baseline["repeated_suffixes"] == [541, 577] and baseline["overlap_samples"] == 4801 and
          tuple(x["start_frame"] for x in spans) == EDGES[:-1] and
          tuple(x["end_frame_exclusive"] for x in spans) == EDGES[1:], "source evidence drift")
    check(baseline["video_sha256"] == sha(film) and baseline["pcm_sha256"] == sha(pcm), "wrong program")
    for k, blob in raw.items():
        history.link(pins, root/base.OUT/k, sha(blob))
    first, held, revisions, prior, families = audit.signed(root, pins, previous.OUT, V422,
        "FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv", "SUMMARY.json", "FAMILY_SCOPE.csv")
    queue = [dict(x, group=int(x["group"])) for x in first]
    playlist = root/watch.hub.HUB/previous.NAME
    history.link(pins, playlist, prior["sha256"])
    check(watch.hub.playlist(queue) == playlist.read_bytes(), "previous queue")
    for q in queue:
        history.link(pins, Path(q["review_file"]), q["sha256"])
        history.link(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    metadata, chapters = chapter_index(records)
    refs = base.templates(root, pins)
    voices = [x for x in tracks if x["bus"] == "VOICE"]
    media, checks, pictures = [], {}, {}
    with TemporaryDirectory(dir=dest.parent if dest and create else root, prefix="story9_tmp_") as td:
        folder = dest if dest is not None else Path(td)
        cues, filters, captions = prepare(pins, folder, create or dest is None, chapters, tracks)
        sound, meta = Path(td)/"mix.f32le", Path(td)/"bookmarks.ffmeta"
        if create:
            pcm.tofile(sound)
            meta.write_bytes(metadata)
            check(file_sha256(sound) == baseline["pcm_sha256"] and meta.read_bytes() == metadata, "mix changed")
        for lang in top.LANG:
            expected = rocket.render(film, filters.get(lang), folder)
            pictures[lang] = sha(expected)
            if dest is not None:
                row, checks[lang] = edition(dest, create, root, film, expected, cues, lang, pcm, chapters,
                                            sound, meta, refs, voices)
                media.append(row)
            elif lang in cues:
                visible = grid.compare_pixels(rocket.band(film), rocket.band(expected), rocket.band(expected),
                                              cues[lang], "ac7108", lang)
                check(not visible["weak"], f"weak subtitle edge: {visible['weak'][:2]}")
            del expected
    check(len(set(pictures.values())) == 3, "language alias")
    if dest is None:
        print("preflight", pictures, len(pins), flush=True)
        return
    check(len({x["sha256"] for x in media}) == 3 and len({x["aac"] for x in checks.values()}) == 1 and
          len({x["pts"]["pts_sha256"] for x in checks.values()}) == 1 and
          checks["ja"]["signals"]["visible"] == checks["zh"]["signals"]["visible"] ==
          sum(x["caption_end"]-x["caption_first"] for x in voices), "edition drift")
    proof = history.json_bytes(dict(schema="native416_ac7108_v427", family=FAMILY, content_type="story",
        status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", human_approved=False, publishable=False,
        source_media_modified=False, runtime_exact=False, audio_profile="no_bgm", strict_no_bgm=True,
        source_evidence=dict(path=str(root/base.OUT/"SHA256SUMS.txt"), sha256=V426),
        script_lf_sha256=sha(Path(__file__).read_bytes().replace(b"\r\n", b"\n")), media=media, checks=checks,
        frames=base.N, source_frames=5130, held=0, chapters=chapters, captions=captions, options=OPTIONS, intra=INTRA,
        mix=baseline, audio_events=tracks, scope="ac7108 two chapters and result; silent repeated LP suffixes omitted",
        encoder=subprocess.check_output(["ffmpeg", "-version"]).decode().splitlines()[0]))
    primary, = [x for x in media if x["edition"] == "zh"]
    rows = append_group(queue, held, revisions, primary, root/OUT/"PRODUCTION_VERIFICATION.json", sha(proof))
    items, counts = inventory(families, rows, held)
    data = watch.hub.playlist(rows)
    summary = dict(review_groups=len(rows), playlist=str(root/watch.hub.HUB/NAME), sha256=sha(data),
                   total_frames=86697+base.N, seconds=(86697+base.N)/30, languages=Counter(q["edition"] for q in rows),
                   added_from_v422=[39], prior_files_changed=0, native416_families=counts,
                   changed_from_v23=prior["changed_from_v23"], held_groups=sorted(watch.HOLD),
                   separate_pending_effect_audit=[6], pending_card_events=35, approved=False, upload=False)
    out = legacy.br.speech.previous.policy.outputs(summary, pins, FIRST_WATCH=rows, HOLDS=held, REVISIONS=revisions,
                                                  FAMILY_SCOPE=items, EDITIONS=media, CHAPTERS=chapters)
    out["PRODUCTION_VERIFICATION.json"] = proof
    hashes = {k: sha(v) for k, v in out.items() if k != "SHA256SUMS.txt"}
    hashes.update({FILES[x["edition"]]: x["sha256"] for x in media})
    hashes.update(captions["sidecars"])
    out["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items())).encode("utf8")
    if create:
        history.save(dest, out)
    check(set(p.name for p in dest.iterdir()) == set(hashes) | {"SHA256SUMS.txt"} and
          all(file_sha256(dest/k) == v for k, v in hashes.items()) and
          all((dest/k).read_bytes() == v for k, v in out.items()), "altered artifacts")
    print("sums", sha(out["SHA256SUMS.txt"]), "playlist", sha(data))
    return rows, data


def run(root, mode):
    if mode == "save":
        require_schedulable(FAMILY)
    dest, hub = root/OUT, root/watch.hub.HUB
    check(hub.resolve(strict=True).parent == root and (hub/"CURRENT_REVIEW").resolve(strict=True) ==
          (hub/"releases"/watch.hub.RELEASE).resolve(strict=True), "unexpected hub")
    if mode == "preflight":
        return build(root, None, False)
    path = hub/NAME
    check(mode in ("save", "verify"), "mode")
    if mode == "save" and not dest.exists():
        check(not path.exists(), "unexpected playlist")
        with TemporaryDirectory(dir=root, prefix="story9_revision_") as tmp:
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
