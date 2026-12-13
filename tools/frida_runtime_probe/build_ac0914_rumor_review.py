"""One review-only chaptered ac0914 foreground reel with a single watch-list entry."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac0914_rumor_coverage as base
from . import build_ac7108_story_review as prior
from . import build_ac5101_draw_review as previous
from .audit_final_media_history import check, file_sha256, sha

geo, history, audit = base.geo, base.history, base.audit
watch, grid, legacy, rocket, top = prior.watch, prior.grid, prior.legacy, prior.rocket, prior.top
HUMAN, STOP = prior.HUMAN, prior.STOP
TOOL = base.card.six.TOOL
V432 = "FCA5348302F7C6E9914F5659B1D0FE99F09D59F8917FFAF3B65B7EE13378D420"
V434 = "E62D60694F41A30F7AC3EF702EB874F141A1204D7BFA5FC524D1E75A2166E3DE"
OUT = "native416_ac0914_rumor_review_v435_20261214"
NAME = "REVIEW_v435_30groups.m3u8"
TITLE = "传闻讲述人（五则传闻与六种预告图层合集）_ac0914"
FAMILY = base.F
FILES = {k: TITLE+"__"+k+".mp4" for k in top.LANG}
TEXT = TOOL/"translations/ac0914_rumor_review_v435.json"
TEXT_SHA = "02A13073B787CBB151A08D061E1081F116A5890716079A698B60FD2F94CB044C"
TITLES = ("登场", "退场之一", "你听说了吗", "退场之二", "绝交证明书", "和好的代价",
          "神明的约定", "参拜", "幸运水", "好运用完之后", "没有名字的人工智能", "电波中的孤独",
          "想找回的记忆", "记忆博物馆", "小有机会", "激热", "命运分岔", "接下来有盼头了？",
          "Magia挑战", "泳装少女")
EDGES = (0, 200, 264, 551, 615, 816, 1049, 1259, 1459, 1638, 1785, 2161, 2370, 2745, 2962, 3162, 3384,
         3584, 3784, 3984, base.N)
# One luma sample disappears between 567 and the matte at 568. Protect
# that transition independently; chapter bookmarks stay on the original cuts.
INTRA = sorted(set(EDGES[:-1]) | {568})
REFERENCE = {"none": "5DF07414095CC90C36144EE4A97C640915F79BFE03C1EC9B212F94DEF5A1FEF2",
             "ja": "7B56E7CC2EF4367DFA45E419678C3C694F9AD441A3CE1C618B665DCD7D805F91",
             "zh": "63EBE715E259E373359E43348961DD70A477E18FB42441C4BE858FFED588D4E0"}
OPTIONS = ["-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "medium", "-crf", "13", "-bf", "0",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movie_timescale", "48000",
           "-video_track_timescale", "15360", "-movflags", "+faststart"]


def windows(plan, chapters, lines):
    lookup = geo.keyed(plan["pages"], "key")
    spatial = geo.keyed(chapters, "event")
    check(plan["status"] == "DRAFT_NOT_OWNER_APPROVED" and plan["scope"] == "ac0914 foreground"
          and set(lookup) == {x["key"] for x in lines} and len(lookup) == 41 and
          [x["key"] for x in lines] == [k for keys in base.PAGE_KEYS for k in keys], "caption roster")
    pages, cues, last = [], {"ja": [], "zh": []}, 0
    for x in lines:
        ch, item = spatial[x["event"]], lookup[x["key"]]
        a, b = x["start_frame"], x["end_frame_exclusive"]
        check(all(item[k] == x[k] for k in ("host_sha256", "request", "text"))
              and ch["cut_sha256"] == x["cut_sha256"] and last <= a < b <= ch["end_frame_exclusive"]
              and a == ch["start_frame"]+x["local_first"], "unbound page")
        last = b
        page = dict(x, approved=False)
        for lang, label in (("ja", x["text"]), ("zh", item["zh"])):
            if lang == "ja" and x["key"] == "008":
                label = label.replace("ほうが", "ほうが\n")
            check(label.strip() and 1 <= len(label.split("\n")) <= 2 and
                  all(0 < len(z) <= 18 for z in label.split("\n")), "bad caption text")
            cues[lang].append(dict(start_ms=a*1000//30, end_ms=b*1000//30, text=label))
            page[lang] = label
        pages.append(page)
    return cues, pages


def prepare(pins, folder, write, chapters, lines):
    plan = geo.pinned(pins, TEXT, TEXT_SHA)
    cues, pages = windows(plan, chapters, lines)
    font = Path("C:/Windows/Fonts/msyh.ttc")
    history.link(pins, font, "D79C55E68B1131EEA0CC1C47BE4F572D964F28C682E143DB2AD09C1E4CB07A3F")
    style = geo.pinned(pins, TOOL/"subtitle_layout_profiles/project_approved_zh_video_subtitle_layout_416x232_v1.json",
                       "8F21374546B27361AB88DD8D61E646B60FE976B6E95FE0C94413E7646817B943")
    style = dict(style, font_size=18)
    filters, sidecars = {}, {}
    for lang, text in cues.items():
        path = folder/f"ac0914__{lang}.srt"
        if write:
            grid.cap.assert_srt_round_trip(path, text)
        check(not path.is_symlink() and grid.exits.parse_srt(path) == text, "altered captions")
        sidecars[path.name] = file_sha256(path)
        vf = grid.cap.subtitle_filter(style, srt_path=path.name, fonts_dir=font.parent.as_posix().replace(":", "\\:"))
        filters[lang] = "settb=1/30000,setpts=N*1000+1,"+vf+",settb=1/30,setpts=N"
    return cues, filters, dict(pages=pages, sidecars=sidecars, approved=False, windows="parent keys plus marked terminal holds",
                               review_layout=style)


def chapter_index(records):
    meta = [";FFMETADATA1"]
    chapters = []
    check(tuple(x["event"] for x in records) == tuple(map(base.event, base.ORDER)), "event order")
    for i, (x, name, a, b) in enumerate(zip(records, TITLES, EDGES[:-1], EDGES[1:], strict=True), 1):
        title = f"{i:02} {name}"
        check((x["start_frame"], x["end_frame_exclusive"]) == (a, b), "chapter bounds")
        chapters.append(dict(x, title=title))
        meta.extend(["[CHAPTER]", "TIMEBASE=1/30", f"START={a}", f"END={b}", "title="+title])
    return ("\n".join(meta)+"\n").encode(), chapters


def check_index(chapters, result, keyframes):
    check(len(result) == len(chapters) == 20, "missing bookmarks")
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
    check(not failed, f"changed frames: {failed[:3]}")
    return checks


def edition(dest, create, root, film, expected, cues, lang, pcm, chapters, sound, meta, refs, tracks):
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
    wave = base.story.alias.fx.audio(path)
    voice_windows = [dict(start_frame=t["sample"]//base.SPF, end_frame_exclusive=(t["end_sample"]+base.SPF-1)//base.SPF)
                     for t in tracks if t["bus"] == "VOICE"]
    all_windows = [dict(start_frame=t["sample"]//base.SPF, end_frame_exclusive=(t["end_sample"]+base.SPF-1)//base.SPF)
                   for t in tracks]
    qa.update(min_request_mix=base.story.alias.fx.similarity(pcm, wave, all_windows),
              audio_similarity=base.story.alias.fx.similarity(pcm, wave, chapters), peak=float(np.abs(wave).max()),
              min_voice_mix=base.story.alias.fx.similarity(pcm, wave, voice_windows), bookmarks=bookmarks(path, chapters),
              source=sha(expected), decoded=sha(decoded), fidelity=fidelity(film, expected, decoded),
              bgm_screen=base.story.screen(wave, refs))
    check(qa["peak"] < 1 and min(qa["audio_similarity"], qa["min_voice_mix"], qa["min_request_mix"]) > .98 and
          abs(row["duration_seconds"]-base.N/30) < .001, "mix quality")
    if lang in cues:
        signals = grid.compare_pixels(rocket.band(film), rocket.band(expected), rocket.band(decoded),
                                      cues[lang], "ac0914", lang)
        check(not signals["weak"], f"weak subtitle edge: {signals['weak'][:2]}")
        qa["signals"] = signals
    print(lang, row["sha256"], qa["audio_similarity"], qa["min_voice_mix"], flush=True)
    return row, qa


def append_group(queue, held, revisions, replacement, evidence, digest):
    check(replacement["edition"] == "zh" and replacement["audio_profile"] == "no_bgm" and
          replacement["human_status"] == HUMAN and replacement["publish_status"] == STOP and
          replacement["automatic_qa"] == "PASSED" and replacement["frame_count"] == base.N, "review only")
    row = dict(group=40, review_group_id="ac0914_rumor_foreground_v435", family=FAMILY, title=TITLE,
               content_type="gameplay_effect", event_container_count=20, unique_complete_presentation_count=20,
               edition="zh", primary_review=True, evidence_path=str(evidence), evidence_sha256=digest,
               review_file=replacement["path"], source_file=replacement["path"], link_mode="index_only",
               samefile=True, fps=replacement["frame_rate"])
    for k in queue[0].keys()-row.keys():
        row[k] = replacement[k]
    rows = [*queue, row]
    exclude = {x["sha256"] for x in held} | {x["old_sha256"] for x in revisions}
    check(len(held) == 30 and {int(x["group"]) for x in held} == watch.HOLD and
          len({x["sha256"] for x in rows}) == len({x["family"] for x in rows}) == 30 and
          [x["group"] for x in rows] == sorted(set(range(1, 41))-watch.HOLD) and
          sum(int(x["frame_count"]) for x in rows) == 98262+base.N and
          all(x["sha256"] not in exclude and not watch.gate.history_hold(x["sha256"]) and
              x["human_status"] == HUMAN and x["automatic_qa"] == "PASSED" and x["publish_status"] == STOP and
              x["audio_profile"] == ("silent" if x["edition"] == "material" else "no_bgm") for x in rows),
          "queue drift")
    return rows


def inventory(families, rows, held):
    by_family = geo.keyed(rows, "family")
    withdrawn = {x["family"] for x in held}
    old = {x["family"] for x in families if x["status"] in ("FIRST_WATCH", "FIRST_WATCH_CARD_COMPOSITE_REVIEW")}
    check(len(families) == len(geo.keyed(families, "family")) == 116 and
          old == set(by_family)-{FAMILY} and not withdrawn.intersection(by_family) and
          withdrawn == {x["family"] for x in families if x["status"] == "HOLD"} and
          FAMILY in by_family and len(old) == 29, "incorrect baseline")
    items = []
    for x in families:
        f = x["family"]
        if f == FAMILY:
            check(x["status"] == "AUDIENCE_CODE_AUDIT" and not x["path"] and not x["sha256"], "scope drift")
            x = dict(x, status="FIRST_WATCH_FOREGROUND_REVIEW", path=by_family[f]["review_file"],
                     sha256=by_family[f]["sha256"])
        if f in by_family:
            check(x["path"] == by_family[f]["review_file"] and x["sha256"] == by_family[f]["sha256"] and
                  x["human_approved"] == x["publish"] == "False", "review source drift")
        items.append(x)
    counts = Counter(x["status"] for x in items)
    check(counts == dict(FIRST_WATCH=28, FIRST_WATCH_CARD_COMPOSITE_REVIEW=1,
                         FIRST_WATCH_FOREGROUND_REVIEW=1, HOLD=10, CLASSIFICATION_PENDING=18,
                         AUDIENCE_CODE_AUDIT=53, QUARANTINED=5), "changed coverage")
    return items, counts


def build(root, dest, create):
    raw, film, pcm, records, tracks, lines, baseline = base.build(root)
    pins = {}
    check(sha(raw["SHA256SUMS.txt"]) == V434 and baseline["family"] == FAMILY and
          not baseline["runtime_exact"] and baseline["bgm"] == 0 and baseline["captions"] == 42 and
          baseline["trimmed"] == 705 and baseline["retained_frames"] == base.N and
          Counter(t["bus"] for t in tracks) == {"VOICE": 21, "SE": 27}, "source evidence drift")
    check(baseline["video_sha256"] == sha(film) and baseline["pcm_sha256"] == sha(pcm), "wrong program")
    for k, blob in raw.items():
        history.link(pins, root/base.OUT/k, sha(blob))
    first, held, revisions, prior, families = audit.signed(root, pins, previous.OUT, V432,
        "FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv", "SUMMARY.json", "FAMILY_SCOPE.csv")
    queue = [dict(x, group=int(x["group"])) for x in first]
    playlist = root/watch.hub.HUB/previous.NAME
    history.link(pins, playlist, prior["sha256"])
    check(watch.hub.playlist(queue) == playlist.read_bytes(), "previous queue")
    for q in queue:
        history.link(pins, Path(q["review_file"]), q["sha256"])
        history.link(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    metadata, chapters = chapter_index(records)
    refs = base.story.templates(root, pins)
    media, checks, pictures = [], {}, {}
    with TemporaryDirectory(dir=dest.parent if dest and create else root, prefix="rumor_tmp_") as td:
        folder = dest if dest is not None else Path(td)
        cues, filters, captions = prepare(pins, folder, create or dest is None, chapters, lines)
        sound, meta = Path(td)/"mix.f32le", Path(td)/"bookmarks.ffmeta"
        if create:
            pcm.tofile(sound)
            meta.write_bytes(metadata)
            check(file_sha256(sound) == baseline["pcm_sha256"] and meta.read_bytes() == metadata, "mix changed")
        for lang in top.LANG:
            expected = rocket.render(film, filters.get(lang), folder)
            pictures[lang] = sha(expected)
            check(pictures[lang] == REFERENCE[lang], f"{lang} display drift")
            if dest is not None:
                row, checks[lang] = edition(dest, create, root, film, expected, cues, lang, pcm, chapters,
                                            sound, meta, refs, tracks)
                media.append(row)
            elif lang in cues:
                visible = grid.compare_pixels(rocket.band(film), rocket.band(expected), rocket.band(expected),
                                              cues[lang], "ac0914", lang)
                check(not visible["weak"], f"weak subtitle edge: {visible['weak'][:2]}")
            del expected
    check(len(set(pictures.values())) == 3, "language alias")
    if dest is None:
        print("preflight", pictures, len(pins), flush=True)
        return
    check(len({x["sha256"] for x in media}) == 3 and len({x["aac"] for x in checks.values()}) == 1 and
          len({x["pts"]["pts_sha256"] for x in checks.values()}) == 1 and
          checks["ja"]["signals"]["visible"] == checks["zh"]["signals"]["visible"] ==
          sum(x["end_frame_exclusive"]-x["start_frame"] for x in lines) == 2640, "edition drift")
    proof = history.json_bytes(dict(schema="native416_ac0914_v435", family=FAMILY, content_type="gameplay_effect",
        status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", human_approved=False, publishable=False,
        source_media_modified=False, runtime_exact=False, audio_profile="no_bgm", strict_no_bgm=True,
        source_evidence=dict(path=str(root/base.OUT/"SHA256SUMS.txt"), sha256=V434),
        script_lf_sha256=sha(Path(__file__).read_bytes().replace(b"\r\n", b"\n")), media=media, checks=checks,
        frames=base.N, source_frames=4799, held=90, chapters=chapters, captions=captions, options=OPTIONS, intra=INTRA,
        mix=baseline, audio_events=tracks, scope="ac0914 foreground reel on neutral matte, not a device background",
        encoder=subprocess.check_output(["ffmpeg", "-version"]).decode().splitlines()[0]))
    primary, = [x for x in media if x["edition"] == "zh"]
    rows = append_group(queue, held, revisions, primary, root/OUT/"PRODUCTION_VERIFICATION.json", sha(proof))
    items, counts = inventory(families, rows, held)
    data = watch.hub.playlist(rows)
    summary = dict(review_groups=len(rows), playlist=str(root/watch.hub.HUB/NAME), sha256=sha(data),
                   total_frames=98262+base.N, seconds=(98262+base.N)/30, languages=Counter(q["edition"] for q in rows),
                   added_from_v432=[40], prior_files_changed=0, native416_families=counts,
                   changed_from_v23=prior["changed_from_v23"], held_groups=sorted(watch.HOLD),
                   separate_pending_effect_audit=prior["separate_pending_effect_audit"],
                   card_events_pending_device=prior["card_events_pending_device"], pending_card_events=0,
                   unverified_remaps=prior["unverified_remaps"], pending_foreground_context=[40],
                   approved=False, upload=False)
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
    dest, hub = root/OUT, root/watch.hub.HUB
    check(hub.resolve(strict=True).parent == root and (hub/"CURRENT_REVIEW").resolve(strict=True) ==
          (hub/"releases"/watch.hub.RELEASE).resolve(strict=True), "unexpected hub")
    if mode == "preflight":
        return build(root, None, False)
    path = hub/NAME
    check(mode in ("save", "verify"), "mode")
    if mode == "save" and not dest.exists():
        check(not path.exists(), "unexpected playlist")
        with TemporaryDirectory(dir=root, prefix="rumor_revision_") as tmp:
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
