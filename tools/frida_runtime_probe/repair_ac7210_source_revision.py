"""Restore weak transitions in group 08 from the selected original 416x232 ranges, without retiming."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_story_ordinals as audit
from .audit_final_media_history import check, file_sha256, sha

top, history, geo, legacy = audit.top, audit.history, audit.geo, audit.legacy
watch, grid = top.watch, top.grid
OUT = "native416_ac7210_source_revision_v409_20261213"
V408 = "04EB056803FCECB9EC3AB400D998ED9266595BE21A3B3D998BEB454090EB347F"
NAME = "REVIEW_v409_25groups.m3u8"
TITLE = "八千代与鹤乃火箭突击（五段原画修订）_ac7210"
FILES = {k: TITLE+"__"+k+".mp4" for k in top.LANG}
FRAMES = 1354
READ = [*top.FF, "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", "416x232", "-framerate", "30", "-i", "pipe:0"]
# In a uniform CRF 14 pass two very small transitions inside 1532 disappeared.
OPTIONS = ["-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "slow", "-crf", "17",
           "-x264-params", "zones=1248,1259,q=6", "-pix_fmt", "yuv420p", "-c:a", "copy",
           "-movie_timescale", "48000", "-video_track_timescale", "15360", "-movflags", "+faststart"]


def place(film, clip, section, cursor):
    i, j, hold = (section[k] for k in ("start", "end", "hold"))
    check(cursor == i < j <= j+hold <= len(film) and j-i == len(clip)
          and film.shape[1:] == clip.shape[1:], "gap, overlap, missing frame or invented repeat")
    film[i:j] = clip
    film[j:j+hold] = clip[-1]
    return j+hold


def master(root, pins, chapters, manifests, sections):
    layers, db, archives = audit.sources(root, pins)
    plan = audit.coverage(8, chapters, manifests, layers, db)
    check([(x["end"], x["hold"]) for x in plan if x["hold"]] == [(405, 83), (1043, 97)] and
          len({x["identity"] for x in plan}) == 13 and db["patch:1526"]["raw_sha256"] ==
          db["patch:1527"]["raw_sha256"], "changed authored coverage")
    film = np.empty((FRAMES, legacy.Y*3//2), dtype=np.uint8)
    cursor = 0
    for row, expected in zip(plan, sections, strict=True):
        raw, _, opaque, audio = audit.original(db[row["identity"]], archives)
        check(all(str(row[k]) == expected[k] for k in row) and opaque == len(raw) and not audio
              and sha(raw) == expected["decoded_sha256"], "unknown layer or source drift")
        cursor = place(film, raw, row, cursor)
    check(cursor == FRAMES, "short assembly")
    return film


def render(film, vf, folder):
    if not vf:
        return film
    cmd = [*READ, "-an", "-vf", "setsar=1,"+vf, "-fps_mode", "passthrough",
           "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1"]
    data = subprocess.check_output(cmd, input=memoryview(film).cast("B"), cwd=folder, timeout=90)
    return np.frombuffer(data, np.uint8).reshape(film.shape)


def band(yuv):
    return np.ascontiguousarray(yuv[:, :legacy.Y].reshape(-1, 232, 416)[:, 154:])


def ensure_quality(stats):
    check(stats["visible"] >= 950 and stats["ambiguous"] == stats["collapsed"] == 0
          and stats["mean"] < 0.6 and stats["peak"] < 1.3 and stats["yuv_mean"] < 1.6,
          f"loss after encode: {stats}")


def edition(dest, create, original, report, film, expected, pages, lang, matches):
    old = Path(original["path"])
    target = dest/FILES[lang]
    if create:
        cmd = [*READ, "-i", str(old), "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1",
               "-map_chapters", "-1", "-vf", "setsar=1", *OPTIONS, str(target)]
        subprocess.run(cmd, input=memoryview(expected).cast("B"), check=True, timeout=150)
    check(target.is_file() and not target.is_symlink() and target.resolve().parent == dest.resolve(),
          "wrong file")
    row, qa = grid.media_record(target, dest.parent/OUT/FILES[lang], original)
    check(qa["aac"] == report["checks"][lang]["aac"] and qa["pts"]["pts_sha256"] ==
          report["checks"][lang]["pts"]["pts_sha256"] and row["sha256"] != original["sha256"] and
          target.stat().st_size < old.stat().st_size*1.38, "audio, clock, picture or bitrate drift")
    decoded = legacy.decode(target, FRAMES)
    stats = audit.fidelity.compare(expected, decoded)
    ensure_quality(stats)
    check(not audit.lost(film, decoded, 0), "collapsed original transition")
    if lang != "none":
        signals = grid.compare_pixels(band(film), band(expected), band(decoded), pages[lang], "ac7210", lang)
        check(signals["visible"] == report["signals"][lang]["visible"] == 109 and not signals["weak"],
              "caption mismatch")
        qa["signals"] = signals
    for item in matches:
        i, j = int(item["start"]), int(item["end"])
        local = audit.fidelity.compare(expected[i:j], decoded[i:j])
        check(not local["ambiguous"] and not local["collapsed"] and
              (lang != "none" or local["mean"] < float(item["mean"])), "local regression "+item["identity"])
        qa.setdefault("ranges", {})[item["identity"]] = local
    check(len(qa["ranges"]) == 13, "missing local checks")
    qa.update(source=sha(expected), decoded=sha(decoded), fidelity=stats, path_before=str(old))
    row.update(bytes=target.stat().st_size, human_status="HUMAN_PLAYBACK_REQUIRED", automatic_qa="PASSED",
               audio_profile="no_bgm", publish_status="DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES")
    print(lang, row["bytes"], stats, flush=True)
    return row, qa


def replace_item(queue, held, revisions, replacement, evidence_path, digest):
    old, = [q for q in queue if q["group"] == 8]
    check(old["family"] == "ac7210" and old["edition"] == replacement["edition"] == "zh" and
          old["human_status"] == replacement["human_status"] == "HUMAN_PLAYBACK_REQUIRED" and
          old["publish_status"] == replacement["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES"
          and int(old["frame_count"]) == replacement["frame_count"] == FRAMES, "wrong replacement")
    new = dict(old, title=TITLE, review_group_id="ac7210_native416_v409", source_file=replacement["path"],
               review_file=replacement["path"], link_mode="index_only", samefile="True",
               sha256=replacement["sha256"], evidence_path=str(evidence_path), evidence_sha256=digest,
               probe_sha256=replacement["probe_sha256"])
    changes = [*revisions, dict(group=8, family="ac7210", old_path=old["review_file"], old_sha256=old["sha256"],
                               replacement=new["review_file"], sha256=new["sha256"], frame_delta=0,
                               reason="DIRECT_NATIVE_DECODE_WEAK_TRANSITIONS", approval=False, publish=False)]
    rows = [new if x["group"] == 8 else x for x in queue]
    exclude = {x["sha256"] for x in held} | {x["old_sha256"] for x in changes}
    check(len(held) == 30 and {int(x["group"]) for x in held} == watch.HOLD and
          len({x["sha256"] for x in rows}) == len({x["family"] for x in rows}) == 25 and
          [x["group"] for x in rows] == sorted(set(range(1, 36))-watch.HOLD) and
          sum(int(x["frame_count"]) for x in rows) == 74896 and
          all(x["sha256"] not in exclude and not watch.gate.history_hold(x["sha256"]) and
              x["human_status"] == "HUMAN_PLAYBACK_REQUIRED" and x["automatic_qa"] == "PASSED" and
              x["audio_profile"] == ("silent" if x["edition"] == "material" else "no_bgm") for x in rows),
          "queue drift")
    return rows, changes


def build(root, dest, create):
    pins = {}
    first, held, revisions, previous = audit.signed(root, pins, top.OUT, audit.V407,
        "FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv", "SUMMARY.json")
    queue = [dict(x, group=int(x["group"])) for x in first]
    playlist = root/watch.hub.HUB/top.NAME
    history.link(pins, playlist, previous["sha256"])
    check(watch.hub.playlist(queue) == playlist.read_bytes(), "previous queue")
    for q in queue:
        history.link(pins, Path(q["review_file"]), q["sha256"])
        history.link(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    q, = [x for x in queue if x["group"] == 8]
    sections, comparisons = audit.signed(root, pins, audit.OUT, V408, "SECTIONS.csv", "COMPARISONS.csv")
    matches = [x for x in comparisons if x["group"] == "8" and x["stage"] == "none"]
    report, chapters, manifests = audit.story(q, pins)
    check(report["audio_profile"] == "no_bgm" and not report["human_approved"] and
          not report["publishable"] and not report["runtime_exact"], "prior verdict drift")
    before = {x["edition"]: x for x in report["media"]}
    for x in before.values():
        history.link(pins, Path(x["path"]), x["sha256"])
    ref = report["source_evidence"]
    prior = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    folder = Path(q["evidence_path"]).parent
    pages, filters, captions = grid.subtitles(root, "ac7210", prior, folder, pins, False)
    check(captions == report["captions"] and captions["pages"] == 4 and captions["final_pairs"] == 1,
          "subtitle or speaker layout drift")
    for name, digest in captions["sidecars"].items():
        history.link(pins, folder/name, digest)
    film = master(root, pins, chapters, manifests, [s for s in sections if s["group"] == "8"])
    media, checks, pictures = [], {}, {}
    for lang in top.LANG:
        expected = render(film, filters.get(lang), folder)
        pictures[lang] = sha(expected)
        if dest is not None:
            row, checks[lang] = edition(dest, create, before[lang], report, film, expected, pages, lang, matches)
            media.append(dict(row, path=str(root/OUT/FILES[lang])))
        del expected
    check(len(set(pictures.values())) == 3, "language alias")
    if dest is None:
        print("preflight", pictures, len(pins), flush=True)
        return
    check(len({x["sha256"] for x in media}) == 3 and len({x["aac"] for x in checks.values()}) == 1,
          "edition drift")
    proof = history.json_bytes(dict(schema="native416_ac7210_v409", family="ac7210",
        status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", human_approved=False, publishable=False,
        source_media_modified=False, runtime_exact=False, audio_profile="no_bgm", strict_no_bgm=True,
        source_evidence=dict(path=q["evidence_path"], sha256=q["evidence_sha256"]), source_ordinal_check=V408,
        script_lf_sha256=sha(Path(__file__).read_bytes().replace(b"\r\n", b"\n")), media=media, checks=checks,
        frames=FRAMES, source_frames=1174, held=180, hold_policy="inherited editorial; not runtime proof",
        chapters=chapters, captions=captions, options=OPTIONS, scope="same five selected cuts; no extra effects",
        encoder=subprocess.check_output(["ffmpeg", "-version"]).decode().splitlines()[0]))
    rows, changes = replace_item(queue, held, revisions, media[-1], root/OUT/"PRODUCTION_VERIFICATION.json", sha(proof))
    data = watch.hub.playlist(rows)
    summary = dict(review_groups=25, playlist=str(root/watch.hub.HUB/NAME), sha256=sha(data),
                   total_frames=74896, seconds=74896/30, languages=previous["languages"],
                   changed_from_v407=[8], changed_from_v23=sorted([int(x["group"]) for x in changes]),
                   held_groups=sorted(watch.HOLD), separate_pending_effect_audit=[6], approved=False, upload=False)
    out = legacy.br.speech.previous.policy.outputs(summary, pins, FIRST_WATCH=rows, HOLDS=held, REVISIONS=changes)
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
        with TemporaryDirectory(dir=root, prefix="rocket_revision_") as tmp:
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
