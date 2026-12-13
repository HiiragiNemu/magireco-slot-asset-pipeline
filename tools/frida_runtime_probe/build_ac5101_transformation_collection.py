"""One chaptered, SE-only transformation collection. Do not promote the card family as a whole."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unicodedata import normalize

import numpy as np

from . import audit_ac5101_transformations as base
from . import build_ac5004_chance_showcase as previous
from .audit_final_media_history import check, file_sha256, sha

audit, geo, history = base.audit, base.geo, base.history
watch, legacy, rocket = previous.watch, previous.legacy, previous.rocket
HUMAN, STOP = previous.HUMAN, previous.STOP
V419 = "7C6E27A2C0BE51400A9D6183691953854A056F4AEF7B7D2C03A34F6071EE7DE8"
V420 = "0B5AFCE97AD7777788271051C78FBDC08EB3B0A81BA7423CBA63391BB225FD8F"
REGISTRY = "AAF5A6A3826F9412F0DC21974E993135FBA28D4783FA527E9D0FC3FE76F38DE0"
OUT = "native416_ac5101_transformation_collection_v422_20261213"
NAME = "REVIEW_v422_28groups.m3u8"
TITLE = "十人变身合集（不含抽卡段）_ac5101"
FILE = TITLE+"__none.mp4"
CODES = ("iro", "mad", "yac", "say", "tur", "kyo", "sana", "mami", "fer", "hom")
# Protect low-amplitude transitions that collapsed at uniform CRF 15, including all LP re-entries.
OPTIONS = ["-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "slow", "-crf", "15",
           "-x264-params", "zones=1931,2102,q=4/3752,3798,q=1/4283,4354,q=4/4700,4809,q=4/"
           "4842,4878,q=4/5335,5372,q=4",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movie_timescale", "48000",
           "-video_track_timescale", "15360", "-movflags", "+faststart"]


def index(rows, registry):
    check(len(rows) == len(CODES) and len({x["event"] for x in rows}) == 10, "missing transformation")
    lines = [";FFMETADATA1"]
    bookmarks = []
    cursor = 0
    for i, (q, code) in enumerate(zip(rows, CODES, strict=True), 1):
        role = registry[code]
        ja = normalize("NFKC", q["label"])
        check(ja.startswith("変身確定;") and ja.endswith("変身_"+q["event"].split("_")[1]), "wrong label")
        person = ja.split(";")[1].split("変身_")[0]
        check(person and role["ja"].endswith(person), "name and sound disagree")
        a, b = q["start_frame"], q["end_frame_exclusive"]
        check(a == cursor and b-a == q["cut_frames"]+q["editorial_tail"] and
              q["cut_frames"] == q["loop"]+q["period"] and q["period"] in (30, 90)
              and q["editorial_tail"] == (q["overrun"]+1599)//1600, "chapter or tail drift")
        title = f'{i:02d} {role["zh"]}'
        lines += ["[CHAPTER]", "TIMEBASE=1/30", f"START={a}", f"END={b}", "title="+title]
        bookmarks.append(dict(event=q["event"], title=title, ja=role["ja"], start_frame=a,
                              end_frame_exclusive=b, loop_start=a+q["loop"], first_pass_end=a+q["cut_frames"],
                              editorial_tail=q["editorial_tail"], request=q["request"]))
        cursor = b
    check(cursor == base.N, "wrong final chapter")
    return ("\n".join(lines)+"\n").encode("utf8"), bookmarks


def check_index(chapters, result, keyframes):
    check(len(result) == len(chapters) == 10, "missing bookmarks")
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


def tail_similarity(ref, got):
    # Test only the additional LP span: a loud last second must not hide a muted tail.
    # Exclude the last AAC block, whose window may straddle the next effect.
    check(len(ref) == len(got) > 2048 and ref.shape == got.shape, "short tail")
    x, y = ref[:-1024].astype(np.float64), got[:-1024].astype(np.float64)
    a, b = float(np.sum(x*x)), float(np.sum(y*y))
    check(a > 0 and b > 0 and .85 < b/a < 1.15, "missing or amplified tail")
    value = float(np.sum(x*y)/np.sqrt(a*b))
    check(value > .98, "shifted tail")
    return dict(similarity=value, energy_ratio=b/a, tested_samples=len(x))


def sound_check(pcm, decoded, rows):
    limit = base.six.limit
    check(np.isfinite(decoded).all() and len(pcm) == base.N*base.SPF, "bad decoded sound")
    score = limit.similarity(pcm, decoded, rows)
    peak = float(np.abs(decoded).max())
    check(peak < 1 and score > .98, "unexpected gain or timing")
    tails = {}
    for x in rows:
        if x["editorial_tail"]:
            t = x["start_frame"]+x["cut_frames"]
            end = x["end_frame_exclusive"]
            # Include the last first-pass second to give the AAC comparison a non-silent anchor.
            interval = dict(start_frame=t-30, end_frame_exclusive=end)
            after = pcm[t*base.SPF:end*base.SPF]
            nz = np.flatnonzero((after != 0).any(1))
            check(len(nz) and int(nz[-1])+1 == x["overrun"], "last sound lost")
            tails[x["event"]] = dict(cosine=limit.similarity(pcm, decoded, [interval]),
                                     tail_only=tail_similarity(after, decoded[t*base.SPF:end*base.SPF]),
                                     nonzero_extent=int(nz[-1])+1, extra_frames=end-t)
    check(set(tails) == set(base.TAILS), "lost LP")
    return dict(min_chapter_similarity=score, peak=peak, tails=tails, decoded_sha256=sha(decoded))


def visual_check(ref, decoded, rows):
    stats = {}
    for q in rows:
        a, b = q["start_frame"], q["end_frame_exclusive"]
        item = audit.fidelity.compare(ref[a:b], decoded[a:b])
        lost = audit.lost(ref[a:b], decoded[a:b], a)
        # Clock, seams, first LP and every LP re-entry are checked separately.
        cuts = ([a] if a else [])+list(range(a+q["loop"], b, q["period"]))
        edges = []
        for i in cuts:
            x = audit.fidelity.compare(ref[i-1:i+1], decoded[i-1:i+1])
            edges.append(dict(frame=i, **x))
        stats[q["event"]] = dict(**item, edges=edges, lost=lost)
        print(q["event"], item["mean"], item["peak"], item["yuv_mean"], item["ambiguous"],
              item["visible"], len(lost), lost[:16], flush=True)
    for event, item in stats.items():
        check(item["visible"] > 60 and item["ambiguous"] == item["collapsed"] == 0 and
              not item["lost"] and item["mean"] < .6 and item["peak"] < 1.3 and item["yuv_mean"] < 1.6 and
              all(not x["collapsed"] and not x["ambiguous"] for x in item["edges"]),
              f"check motion/quality at {event}")
    return stats


def encode(folder, film, pcm, meta, chapters):
    with TemporaryDirectory(dir=folder.parent, prefix="ten_tmp_") as td:
        sound, cues = Path(td)/"se.f32le", Path(td)/"chapters.ffmeta"
        pcm.tofile(sound)
        cues.write_bytes(meta)
        check(file_sha256(sound) == sha(pcm) and cues.read_bytes() == meta, "temporary inputs changed")
        # At 3779 the source changes just two luma samples. Protect the prediction
        # boundary without adding a chapter, a new picture or a clock adjustment.
        intra = {x["start_frame"] for x in chapters} | {3779}
        times = ",".join(f"{i/30:.9f}" for i in sorted(intra))
        cmd = [*rocket.READ, "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", str(sound),
               "-f", "ffmetadata", "-i", str(cues), "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "2",
               "-map_chapters", "2", "-vf", "setsar=1", "-force_key_frames", times, *OPTIONS, str(folder/FILE)]
        subprocess.run(cmd, input=memoryview(film).cast("B"), check=True, timeout=240)


def edition(path, root, film, pcm, records, chapters):
    check(not path.is_symlink() and path.resolve(strict=True).parent == path.parent.resolve() and
          path.name == FILE, "wrong movie")
    qa = legacy.dual.probe(path, base.N)
    row = dict(edition="none", path=str(root/OUT/FILE), sha256=qa.pop("sha256"), **qa.pop("media"),
               bytes=path.stat().st_size, human_status=HUMAN, automatic_qa="PASSED",
               audio_profile="no_bgm", publish_status=STOP)
    check(abs(row["duration_seconds"]-base.N/30) < .001, "duration")
    decoded = legacy.decode(path, base.N)
    qa["video"] = visual_check(film, decoded, records)
    qa["decoded_sha256"] = sha(decoded)
    qa["bookmarks"] = bookmarks(path, chapters)
    qa["se"] = sound_check(pcm, base.six.limit.audio(path), records)
    return row, qa


def append_group(queue, held, revisions, replacement, evidence, digest):
    check(replacement["edition"] == "none" and replacement["audio_profile"] == "no_bgm" and
          replacement["human_status"] == HUMAN and replacement["publish_status"] == STOP and
          replacement["automatic_qa"] == "PASSED" and replacement["frame_count"] == base.N, "review only")
    row = dict(group=38, review_group_id="ac5101_transformations_native416_v422", family=base.FAMILY, title=TITLE,
               content_type="gameplay_effect", event_container_count=10, unique_complete_presentation_count=10,
               edition="none", primary_review=True, evidence_path=str(evidence), evidence_sha256=digest,
               review_file=replacement["path"], source_file=replacement["path"], link_mode="index_only",
               samefile=True, fps=replacement["frame_rate"])
    for k in queue[0].keys()-row.keys():
        row[k] = replacement[k]
    rows = [*queue, row]
    exclude = {x["sha256"] for x in held} | {x["old_sha256"] for x in revisions}
    check(len(held) == 30 and {int(x["group"]) for x in held} == watch.HOLD and
          len({x["sha256"] for x in rows}) == len({x["family"] for x in rows}) == 28 and
          [x["group"] for x in rows] == sorted(set(range(1, 39))-watch.HOLD) and
          sum(int(x["frame_count"]) for x in rows) == 79763+base.N and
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
          old == set(by_family)-{base.FAMILY} and not withdrawn.intersection(by_family) and
          withdrawn == {x["family"] for x in families if x["status"] == "HOLD"} and
          base.FAMILY in by_family and len(old) == 27, "incorrect baseline")
    items = []
    for x in families:
        f = x["family"]
        if f == base.FAMILY:
            check(x["status"] == "CLASSIFICATION_PENDING" and not x["path"] and not x["sha256"], "scope drift")
            x = dict(x, status="FIRST_WATCH_TRANSFORMATIONS_ONLY", path=by_family[f]["review_file"],
                     sha256=by_family[f]["sha256"])
        if f in by_family:
            check(x["path"] == by_family[f]["review_file"] and x["sha256"] == by_family[f]["sha256"] and
                  x["human_approved"] == x["publish"] == "False", "review source drift")
        items.append(x)
    counts = Counter(x["status"] for x in items)
    check(counts == dict(FIRST_WATCH=27, FIRST_WATCH_TRANSFORMATIONS_ONLY=1, HOLD=10, CLASSIFICATION_PENDING=18,
                         AUDIENCE_CODE_AUDIT=55, QUARANTINED=5), "changed coverage")
    return items, counts


def build(root, dest, create):
    raw, film, pcm, records, baseline = base.build(root)
    pins = {}
    check(sha(raw["SHA256SUMS.txt"]) == V420 and baseline["movie_audio"] == "CRIMANA_AUDIO_TRACK_OFF" and
          not baseline["whole_family"] and baseline["selector"] == 2 and not baseline["voice_requests"] and
          baseline["event_effects"] == 20 and not baseline["max_shared"], "source evidence drift")
    for k, blob in raw.items():
        history.link(pins, root/base.OUT/k, sha(blob))
    first, held, revisions, prior, families = audit.signed(root, pins, previous.OUT, V419,
        "FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv", "SUMMARY.json", "FAMILY_SCOPE.csv")
    queue = [dict(x, group=int(x["group"])) for x in first]
    playlist = root/watch.hub.HUB/previous.NAME
    history.link(pins, playlist, prior["sha256"])
    check(watch.hub.playlist(queue) == playlist.read_bytes(), "previous queue")
    for q in queue:
        history.link(pins, Path(q["review_file"]), q["sha256"])
        history.link(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    registry = geo.pinned(pins, base.six.TOOL/"speaker_display_registry_v1.json", REGISTRY)
    meta, chapters = index(records, registry["speakers"])
    check(baseline["film_sha256"] == sha(film) and baseline["pcm_sha256"] == sha(pcm), "wrong program")
    if dest is None:
        print("preflight", base.N, sha(meta), len(pins), flush=True)
        return
    if create:
        encode(dest, film, pcm, meta, chapters)
    row, qa = edition(dest/FILE, root, film, pcm, records, chapters)
    proof = history.json_bytes(dict(schema="native416_ac5101_v422", family=base.FAMILY, content_type="gameplay_effect",
        status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", human_approved=False, publishable=False,
        source_media_modified=False, runtime_exact=False, audio_profile="no_bgm", strict_no_bgm=True,
        source_evidence=dict(path=str(root/base.OUT/"SHA256SUMS.txt"), sha256=V420),
        script_lf_sha256=sha(Path(__file__).read_bytes().replace(b"\r\n", b"\n")), media=[row], checks={"none": qa},
        frames=base.N, held=0, chapters=records, options=OPTIONS, captions=[], mix=baseline,
        scope="Selector 2 only. No card draws or results. Two SE per chapter; intentional LPs, no embedded sound.",
        encoder=subprocess.check_output(["ffmpeg", "-version"]).decode().splitlines()[0]))
    rows = append_group(queue, held, revisions, row, root/OUT/"PRODUCTION_VERIFICATION.json", sha(proof))
    items, counts = inventory(families, rows, held)
    data = watch.hub.playlist(rows)
    summary = dict(review_groups=len(rows), playlist=str(root/watch.hub.HUB/NAME), sha256=sha(data),
                   total_frames=79763+base.N, seconds=(79763+base.N)/30, languages=Counter(q["edition"] for q in rows),
                   added_from_v419=[38], prior_files_changed=0, native416_families=counts,
                   changed_from_v23=prior["changed_from_v23"], held_groups=sorted(watch.HOLD),
                   separate_pending_effect_audit=[6], pending_card_events=35, approved=False, upload=False)
    out = legacy.br.speech.previous.policy.outputs(summary, pins, FIRST_WATCH=rows, HOLDS=held, REVISIONS=revisions,
                                                  FAMILY_SCOPE=items, EDITIONS=[row], CHAPTERS=chapters)
    out["PRODUCTION_VERIFICATION.json"] = proof
    hashes = {k: sha(v) for k, v in out.items() if k != "SHA256SUMS.txt"}
    hashes[FILE] = row["sha256"]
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
        with TemporaryDirectory(dir=root, prefix="transform_revision_") as tmp:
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
