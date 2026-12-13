"""One review group for six Connect Chance colors and a fully exposed waiting-loop cycle."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac5004_chance_layers as chance
from . import audit_ac7210_title_clock as title_clock
from . import build_ac0931_six_intros as previous
from .audit_final_media_history import check, file_sha256, sha

geo, history, audit = previous.geo, previous.history, previous.audit
watch, grid, legacy, top, rocket = previous.watch, previous.grid, previous.legacy, previous.top, previous.rocket
OUT = "native416_ac5004_chance_showcase_v419_20261213"
NAME = "REVIEW_v419_27groups.m3u8"
TITLE = "连接机会（六色标题与待机循环）_ac5004"
FILES = {k: TITLE+"__"+k+".mp4" for k in top.LANG}
V418 = "E010E74B0D2FE5F7D354A12AA29FA35C4ECA24C21485235F70E57108378D4296"
HUMAN, STOP = previous.HUMAN, previous.STOP
OPTIONS = ["-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "slow", "-crf", "16",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movie_timescale", "48000",
           "-video_track_timescale", "15360", "-movflags", "+faststart"]
TEXT = {"ja": "環いろは：コネクトチャンス！", "zh": "环彩羽：连接机会！"}


def windows(chapters, tracks):
    cues, pages = {"ja": [], "zh": []}, []
    voices = geo.keyed([x for x in tracks if x["bus"] == "VOICE"], "event")
    check(len(voices) == len(chapters) == 6 and set(voices) == {x["event"] for x in chapters}, "missing call")
    for chapter in chapters:
        voice = voices[chapter["event"]]
        a = chapter["start_frame"]+20
        b = a+30
        check((voice["request"], voice["sound_id"]) == ("2845", 15603) and voice["local_sample"] == 32000
              and voice["destination_sample"] == a*chance.SPF and b < chapter["cut_end"], "wrong parent cue")
        for lang, text in TEXT.items():
            cues[lang].append(dict(start_ms=a*1000//30, end_ms=b*1000//30, text=text))
        pages.append(dict(event=voice["event"], request="2845", source_label=chance.LABEL,
                          start_frame=a, end_frame_exclusive=b, **TEXT, approved=False))
    return cues, pages


def prepare(pins, folder, write, chapters, tracks):
    cues, pages = windows(chapters, tracks)
    font = Path("C:/Windows/Fonts/msyh.ttc")
    history.link(pins, font, "D79C55E68B1131EEA0CC1C47BE4F572D964F28C682E143DB2AD09C1E4CB07A3F")
    style = geo.pinned(pins, chance.six.TOOL/"subtitle_layout_profiles/project_approved_zh_video_subtitle_layout_416x232_v1.json",
                       "8F21374546B27361AB88DD8D61E646B60FE976B6E95FE0C94413E7646817B943")
    style = dict(style, font_size=18)
    filters, sidecars = {}, {}
    for lang, text in cues.items():
        path = folder/f"ac5004__{lang}.srt"
        if write:
            grid.cap.assert_srt_round_trip(path, text)
        check(not path.is_symlink() and grid.exits.parse_srt(path) == text, "altered captions")
        sidecars[path.name] = file_sha256(path)
        vf = grid.cap.subtitle_filter(style, srt_path=path.name, fonts_dir=font.parent.as_posix().replace(":", "\\:"))
        filters[lang] = "settb=1/30000,setpts=N*1000+1,"+vf+",settb=1/30,setpts=N"
    return cues, filters, dict(pages=pages, sidecars=sidecars, approved=False, windows="editorial_text_on_title_host_clock",
                               review_layout=style)


def edition(dest, create, root, film, expected, cues, lang, pcm, chapters, sound):
    path = dest/FILES[lang]
    if create:
        cmd = [*rocket.READ, "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", str(sound),
               "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1", "-vf", "setsar=1", *OPTIONS, str(path)]
        subprocess.run(cmd, input=memoryview(expected).cast("B"), check=True, timeout=160)
    check(path.is_file() and not path.is_symlink() and path.resolve().parent == dest.resolve(), "wrong media path")
    qa = legacy.dual.probe(path, chance.N)
    row = dict(edition=lang, path=str(root/OUT/path.name), sha256=qa.pop("sha256"), **qa.pop("media"),
               bytes=path.stat().st_size, human_status=HUMAN, automatic_qa="PASSED",
               audio_profile="no_bgm", publish_status=STOP)
    decoded = legacy.decode(path, chance.N)
    wave = chance.six.limit.audio(path)
    qa.update(audio_similarity=chance.six.limit.similarity(pcm, wave, chapters), peak=float(np.abs(wave).max()),
              source=sha(expected), decoded=sha(decoded), fidelity=previous.fidelity(film, expected, decoded, chapters))
    check(qa["peak"] < 1 and qa["audio_similarity"] > .98 and abs(row["duration_seconds"]-chance.N/30) < .001, "mix quality")
    if lang in cues:
        signals = grid.compare_pixels(rocket.band(film), rocket.band(expected), rocket.band(decoded),
                                      cues[lang], "ac5004", lang)
        check(not signals["weak"], "weak subtitle edge")
        qa["signals"] = signals
    return row, qa


def append_group(queue, held, revisions, replacement, evidence, digest):
    check(replacement["edition"] == "zh" and replacement["audio_profile"] == "no_bgm" and
          replacement["human_status"] == HUMAN and replacement["publish_status"] == STOP and
          replacement["automatic_qa"] == "PASSED" and replacement["frame_count"] == chance.N, "review only")
    row = dict(group=37, review_group_id="ac5004_native416_v419", family=chance.FAMILY, title=TITLE,
               content_type="gameplay_effect", event_container_count=7, unique_complete_presentation_count=6,
               edition="zh", primary_review=True, evidence_path=str(evidence), evidence_sha256=digest,
               review_file=replacement["path"], source_file=replacement["path"], link_mode="index_only",
               samefile=True, fps=replacement["frame_rate"])
    for k in queue[0].keys()-row.keys():
        row[k] = replacement[k]
    rows = [*queue, row]
    exclude = {x["sha256"] for x in held} | {x["old_sha256"] for x in revisions}
    check(len(held) == 30 and {int(x["group"]) for x in held} == watch.HOLD and
          len({x["sha256"] for x in rows}) == len({x["family"] for x in rows}) == 27 and
          [x["group"] for x in rows] == sorted(set(range(1, 38))-watch.HOLD) and
          sum(int(x["frame_count"]) for x in rows) == 78676+chance.N and
          all(x["sha256"] not in exclude and not watch.gate.history_hold(x["sha256"]) and
              x["human_status"] == HUMAN and x["automatic_qa"] == "PASSED" and x["publish_status"] == STOP and
              x["audio_profile"] == ("silent" if x["edition"] == "material" else "no_bgm") for x in rows),
          "queue drift")
    return rows


def inventory(families, rows, held):
    by_family = geo.keyed(rows, "family")
    withdrawn = {x["family"] for x in held}
    old = {x["family"] for x in families if x["status"] == "FIRST_WATCH"}
    check(len(families) == len(geo.keyed(families, "family")) == 116 and
          old == set(by_family)-{chance.FAMILY} and not withdrawn.intersection(by_family) and
          withdrawn == {x["family"] for x in families if x["status"] == "HOLD"} and
          chance.FAMILY in by_family and len(old) == 26, "incorrect baseline")
    items = []
    for x in families:
        f = x["family"]
        if f == chance.FAMILY:
            check(x["status"] == "AUDIENCE_CODE_AUDIT" and not x["path"] and not x["sha256"], "already assigned")
            x = dict(x, status="FIRST_WATCH", path=by_family[f]["review_file"], sha256=by_family[f]["sha256"])
        if f in by_family:
            check(x["path"] == by_family[f]["review_file"] and x["sha256"] == by_family[f]["sha256"] and
                  x["human_approved"] == x["publish"] == "False", "review source drift")
        items.append(x)
    counts = Counter(x["status"] for x in items)
    check(counts == dict(FIRST_WATCH=27, HOLD=10, CLASSIFICATION_PENDING=19, AUDIENCE_CODE_AUDIT=55,
                         QUARANTINED=5), "changed coverage")
    return items, counts


def build(root, dest, create):
    raw, film, pcm, records, tracks, baseline = chance.build(root, {})
    pins = {}
    check(sha(raw["SHA256SUMS.txt"]) == V418, "source evidence drift")
    for k, blob in raw.items():
        history.link(pins, root/chance.OUT/k, sha(blob))
    first, held, revisions, prior, families = audit.signed(root, pins, previous.OUT, title_clock.V414,
        "FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv", "SUMMARY.json", "FAMILY_SCOPE.csv")
    queue = [dict(x, group=int(x["group"])) for x in first]
    playlist = root/watch.hub.HUB/previous.NAME
    history.link(pins, playlist, prior["sha256"])
    check(watch.hub.playlist(queue) == playlist.read_bytes(), "previous queue")
    for q in queue:
        history.link(pins, Path(q["review_file"]), q["sha256"])
        history.link(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    media, checks, pictures = [], {}, {}
    with TemporaryDirectory(dir=dest.parent if dest and create else root, prefix="chance_tmp_") as td:
        folder = dest if dest is not None else Path(td)
        cues, filters, captions = prepare(pins, folder, create or dest is None, records, tracks)
        sound = Path(td)/"mix.f32le"
        if create:
            pcm.tofile(sound)
            check(file_sha256(sound) == baseline["pcm_sha256"], "mix changed")
        for lang in top.LANG:
            expected = rocket.render(film, filters.get(lang), folder)
            pictures[lang] = sha(expected)
            if dest is not None:
                row, checks[lang] = edition(dest, create, root, film, expected, cues, lang, pcm, records, sound)
                media.append(row)
            elif lang in cues:
                grid.compare_pixels(rocket.band(film), rocket.band(expected), rocket.band(expected),
                                    cues[lang], "ac5004", lang)
            del expected
    check(len(set(pictures.values())) == 3, "language alias")
    if dest is None:
        print("preflight", pictures, len(pins), flush=True)
        return
    check(len({x["sha256"] for x in media}) == 3 and len({x["aac"] for x in checks.values()}) == 1 and
          len({x["pts"]["pts_sha256"] for x in checks.values()}) == 1 and
          checks["ja"]["signals"]["visible"] == checks["zh"]["signals"]["visible"], "edition drift")
    proof = history.json_bytes(dict(schema="native416_ac5004_v419", family=chance.FAMILY, content_type="gameplay_effect",
        status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", human_approved=False, publishable=False,
        source_media_modified=False, runtime_exact=False, audio_profile="no_bgm", strict_no_bgm=True,
        source_evidence=dict(path=str(root/chance.OUT/"SHA256SUMS.txt"), sha256=V418),
        script_lf_sha256=sha(Path(__file__).read_bytes().replace(b"\r\n", b"\n")), media=media, checks=checks,
        frames=chance.N, title_frames=6*chance.CUT, bare_wait_frames=chance.N-6*chance.CUT, held=0, chapters=records, captions=captions, options=OPTIONS,
        mix=baseline, audio_events=tracks, scope="Six color calls and one wait cycle embedded in the final effect tail; not a silent route",
        encoder=subprocess.check_output(["ffmpeg", "-version"]).decode().splitlines()[0]))
    rows = append_group(queue, held, revisions, media[-1], root/OUT/"PRODUCTION_VERIFICATION.json", sha(proof))
    items, counts = inventory(families, rows, held)
    data = watch.hub.playlist(rows)
    summary = dict(review_groups=len(rows), playlist=str(root/watch.hub.HUB/NAME), sha256=sha(data),
                   total_frames=78676+chance.N, seconds=(78676+chance.N)/30, languages=Counter(q["edition"] for q in rows),
                   added_from_v414=[37], label_only=[], prior_files_changed=0, native416_families=counts,
                   changed_from_v23=prior["changed_from_v23"], held_groups=sorted(watch.HOLD),
                   separate_pending_effect_audit=[6], approved=False, upload=False)
    out = legacy.br.speech.previous.policy.outputs(summary, pins, FIRST_WATCH=rows, HOLDS=held, REVISIONS=revisions,
                                                    FAMILY_SCOPE=items, EDITIONS=media)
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
        with TemporaryDirectory(dir=root, prefix="chance_revision_") as tmp:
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
