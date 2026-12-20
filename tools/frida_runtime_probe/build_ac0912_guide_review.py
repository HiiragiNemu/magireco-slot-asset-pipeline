"""Publish one primary-component review group; retain the old playlist and all source files."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import build_ac0912_guide_edit as edit
from .audit_final_media_history import check, file_sha256, sha

story, geo, history = edit.story, edit.geo, edit.history
watch = story.watch
V442 = "FD4747DED82C3FE1CF3F0ADC16A98140F724D203A8C619AB9C093C956F16D39C"
V438 = "680D2BFBA30E683E5DE2963E5FACC5E521B6F3019B1BE99B75EF747F2387365E"
OUT = "no_bgm_editions_v443_small_guide_native416_20261214"
NAME = "REVIEW_v443_31groups.m3u8"
TITLE = "小丘比的六种动作与大小轮盘（主体演出合集）_ac0906_ac0912"
FAMILY = "ac0912"
FILES = {k: TITLE+"__"+k+".mp4" for k in story.LANG}
META = "PRODUCTION_VERIFICATION.json"
HUMAN, STOP = story.prev.HUMAN, story.prev.STOP
OPTIONS = list(story.prev.OPTIONS)
OPTIONS[OPTIONS.index("-crf")+1] = "11"
MATTE = 192
NONE_R2 = "6B0A182F062B080BC259B94584136A786EA661F333FB35F4B98EB0C02687C2FD"
SPEAKER = "小さいキュゥべえ"
QUARANTINE = {"ac0921", "ac6003", "ac6004", "ac6005", "ac7204"}


def get_edit(root, pins):
    receipt, *values = edit.build(root)
    history.link(pins, root/edit.OUT/"SHA256SUMS.txt", V442)
    check(sha(receipt["SHA256SUMS.txt"]) == V442 and
          set((root/edit.OUT).iterdir()) == {root/edit.OUT/k for k in receipt} and
          all((root/edit.OUT/k).read_bytes() == v for k, v in receipt.items()), "different v442 edit")
    info = json.loads(receipt["SUMMARY.json"])
    film, _, _, _, _, _, cuts = values
    actions = edit.inputs(root, pins)["actions"]
    _, db, packs = edit.base.render_inputs(root, pins)
    # The first trial on dark grey quantized the almost transparent tails to
    # one-code changes. Use a light neutral background, not a threshold on alpha.
    for ch, action in zip(cuts[:6], actions, strict=True):
        a, b = ch["start_frame"], ch["end_frame_exclusive"]
        check(action["event"] == ch["event"] and not ch["panel"] and sha(film[a:b]) == ch["picture_sha256"],
              "foreground edit drift")
        raw, mask, _, stats = edit.base.decode_one(packs, db[action["identity"]])
        check(all(action[k] == str(v) for k, v in stats.items()), "foreground source changed")
        src = edit.rgb(raw)
        mat = np.full((b-a, edit.H, edit.W, 3), MATTE, np.uint8)
        mat[:len(raw)] = geo.duo.source_over(mat[:len(raw)], src, mask.reshape(-1, edit.H, edit.W))
        film[a:b] = edit.yuv(mat)
        ch["picture_sha256"] = sha(film[a:b])
    check(cuts[6]["start_frame"] == 573 and
          all(sha(film[x["start_frame"]:x["end_frame_exclusive"]]) == x["picture_sha256"] for x in cuts),
          "changed non-matte content")
    info.update(before_matte_sha256=info["film_sha256"], film_sha256=sha(film), matte=MATTE)
    return info, values


def options(cuts):
    zones = [(130, 164), (306, 349), (375, 447)]
    zones.extend((x["transition"]+10, x["transition"]+30) for x in cuts if x["result"])
    check(len(zones) == 17 and all(0 <= a < b < edit.N for a, b in zones) and
          all(x[1] < y[0] for x, y in zip(zones, zones[1:])), "bad protective zones")
    return OPTIONS+["-x264-params", "fast-pskip=0:zones="+"/".join(f"{a},{b},q=1" for a, b in zones)]


def caption_revision(cues, tracks):
    """Bind speaker labels to the sqb recordings without changing v442 cue times."""
    voices = sorted((x for x in tracks if x["bus"] == "VOICE"), key=lambda x: x["sample"])
    check(any(("_sqb_"+SPEAKER+"_") in x["code"] for x in voices), "missing speaker evidence")
    ja = []
    for jp, zh, x in zip(cues["ja"], cues["zh"], voices, strict=True):
        name = x["code"].split("_")
        check(len(name) == 4 and name[1] == "sqb" and x["request"] in edit.CALLS and
              name[-1] == edit.CALLS[x["request"]][0] and jp["text"] == name[-1]+"！" and
              zh["text"] == "小丘比："+edit.CALLS[x["request"]][1]+"！" and
              x["clock"] == "parent_frame" and x["sample"] % edit.SPF == 0 and
              jp["start_ms"] == zh["start_ms"] == x["sample"]//edit.SPF*1000//30 and
              jp["end_ms"] == zh["end_ms"], "speaker or language clock drift")
        ja.append(dict(jp, text=SPEAKER+"："+jp["text"]))
    check(len(ja) == 66 and sum(t["text"].endswith("：キュ！") for t in ja) == 44, "missing guide calls")
    return dict(ja=ja, zh=cues["zh"])


def reuse_none(root, dest):
    """Optional read-only reuse; fresh builds need no historical scratch directory."""
    source = root/(OUT+".staging-r2")/FILES["none"]
    target = dest/FILES["none"]
    if not source.exists() or target.exists():
        return
    check(source.is_file() and source.resolve(strict=True) == source and
          not source.is_symlink() and file_sha256(source) == NONE_R2, "different r2 trial")
    target.hardlink_to(source)
    check(target.samefile(source), "NONE link mismatch")


def markers(cuts):
    lines = [";FFMETADATA1"]
    for ch in cuts:
        a, b = ch["start_frame"], ch["end_frame_exclusive"]
        lines.extend(["[CHAPTER]", "TIMEBASE=1/30", f"START={a}", f"END={b}", "title="+ch["title"]])
    return ("\n".join(lines)+"\n").encode()


def keyframes(cuts, cues):
    keys = {c["start_frame"] for c in cuts}
    for c in cuts:
        if c["panel"]:
            keys.add(c["start_frame"]+300)
            keys.add(c["transition"]+11)
            if c["result"]:
                keys.add(c["transition"]+29)
    for x in cues["ja"]:
        keys.update(story.grid.alpha.first_visible(x[k]) for k in ("start_ms", "end_ms"))
    return ",".join(f"{k/30:.9f}" for k in sorted(keys) if k < edit.N)


def encode(path, folder, tmp, film, vf, keys, opts):
    args = [*story.rocket.READ, "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", str(tmp/"mix.pcm"),
            "-f", "ffmetadata", "-i", str(tmp/"markers.txt"), "-map", "0:v:0", "-map", "1:a:0",
            "-map_metadata", "2", "-map_chapters", "2", "-vf", "setsar=1"+(","+vf if vf else ""),
            "-force_key_frames", keys, *opts, str(path)]
    with subprocess.Popen(args, cwd=folder, stdin=subprocess.PIPE) as writer:
        try:
            for i in range(0, len(film), 240):
                block = memoryview(film[i:i+240]).cast("B")
                check(writer.stdin.write(block) == len(block), "short write")
            writer.stdin.close()
            check(writer.wait(timeout=120) == 0, "video encoder exit")
        finally:
            if writer.poll() is None:
                writer.kill()
                writer.wait()


def ref_chunk(film, start, end, vf, folder):
    if not vf:
        return film[start:end]
    check(vf.count("setpts=N*1000+1") == 1, "unrecognized subtitle clock")
    expr = vf.replace("setpts=N*1000+1", f"setpts=(N+{start})*1000+1")
    return story.rocket.render(film[start:end], expr, folder)


def picture_qa(path, folder, film, vf, lang, cues):
    # The reference and the decoder use independent timelines. Keep one
    # frame of overlap at every join. A whole movie is > 2 GiB on Windows.
    args = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0:v:0",
            "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"]
    n = len(film)
    if vf:
        goal = np.empty((n, 78, 416), np.uint8)
        burn = np.empty_like(goal)
    expected_sha, decoded_sha = hashlib.sha256(), hashlib.sha256()
    quality = []
    last_ref = last_actual = None
    with subprocess.Popen(args, stdout=subprocess.PIPE) as decoder:
        try:
            for i in range(0, n, 480):
                stop = min(i+480, n)
                ref = ref_chunk(film, i, stop, vf, folder)
                decoded = np.empty_like(ref)
                check(decoder.stdout.readinto(memoryview(decoded).cast("B")) == decoded.nbytes, "short decode")
                expected_sha.update(ref)
                decoded_sha.update(decoded)
                if vf:
                    goal[i:stop] = story.rocket.band(ref)
                    burn[i:stop] = story.rocket.band(decoded)
                start = i
                if i:
                    start -= 1
                    ref = np.concatenate([last_ref, ref])
                    decoded = np.concatenate([last_actual, decoded])
                last_ref, last_actual = ref[-1:].copy(), decoded[-1:].copy()
                score = story.prev.audit.fidelity.compare(ref, decoded)
                lost = story.prev.audit.lost(film[start:stop], decoded, start)
                check(not lost and not score["collapsed"] and not score["ambiguous"] and score["mean"] < .6 and
                      score["peak"] < 1.3 and score["yuv_mean"] < 1.6,
                      f"picture disagreement {lang} {start}: {score}, {lost[:10]}")
                quality.append(dict(start=start, end=stop, **score))
            check(not decoder.stdout.read(1) and decoder.wait(timeout=30) == 0, "extra frames or decode error")
        finally:
            if decoder.poll() is None:
                decoder.kill()
                decoder.wait()
    result = dict(source=expected_sha.hexdigest().upper(), decoded=decoded_sha.hexdigest().upper(), fidelity=quality)
    if vf:
        flags = story.grid.compare_pixels(story.rocket.band(film), goal, burn, cues[lang], FAMILY, lang)
        check(not flags["weak"], f"unreadable subtitles: {len(flags['weak'])}, {flags['weak'][:2]}")
        result["signals"] = flags
    else:
        check(result["source"] == sha(film) and lang == "none", "unexpected subtitle-free input")
    return result


def lag(decoded, pcm, wave, onset):
    # Subtract all other known stems in this window only. Check the interior
    # to keep the +/-512 sample search away from the ends of the recording.
    lo, hi = onset, onset+len(wave)
    check(0 <= lo < hi <= min(len(decoded), len(pcm)) and len(wave) > 4096, "unbound stem")
    isolated = decoded[lo:hi]-(pcm[lo:hi]-wave)
    offset, score = story.audit.alignment(isolated, wave[1024:-1024], 1024)
    check(offset == 0, f"misplaced cue: {offset} samples at {lo}")
    return score


def sound_qa(path, pcm, bank, refs, tracks, cuts):
    decoded = story.fx.audio(path)
    peak = max(float(decoded.max()), -float(decoded.min()))
    score = story.fx.similarity(pcm, decoded, cuts)
    check(peak < 1 and score > .98, "chapter audio fidelity")
    timings = []
    for x in tracks:
        req, i = x["request"], x["sample"]
        corr = lag(decoded, pcm, bank[req], i)
        timings.append(dict(event=x["event"], request=req, start_sample=i, lag_samples=0, similarity=corr))
    return dict(peak=peak, similarity=score, timings=timings, bgm=story.audit.story.screen(decoded, refs),
                decoded_sha256=sha(decoded))


def verify_media(path, final, film, lang, vf, cues, cuts):
    check(path.resolve(strict=True) == path and not path.is_symlink(), "redirected movie")
    qa = story.legacy.dual.probe(path, len(film))
    row = dict(family=FAMILY, edition=lang, path=str(final/path.name), sha256=qa.pop("sha256"), **qa.pop("media"),
               bytes=path.stat().st_size, human_status=HUMAN, automatic_qa="PASSED",
               audio_profile="no_bgm", publish_status=STOP)
    qa["chapters"] = story.bookmarks(path, cuts)
    qa.update(picture_qa(path, path.parent, film, vf, lang, cues))
    return row, qa


def release(root, folder, create, pins, info, film, pcm, bank, refs, cues, tracks, cuts):
    final = root/OUT
    cues = caption_revision(cues, tracks)
    keys = keyframes(cuts, cues)
    checks, media, sound = {}, [], None
    filters, sidecars = {}, {}
    for lang, entries in cues.items():
        write = create and not (folder/f"{FAMILY}__{lang}.srt").exists()
        vf, sides = story.prepare(pins, folder, write, FAMILY, {lang: entries})
        filters.update(vf)
        sidecars.update(sides)
    with TemporaryDirectory(dir=root, prefix="guide_mix_") as scratch:
        tmp = Path(scratch)
        if create:
            pcm.tofile(tmp/"mix.pcm")
            (tmp/"markers.txt").write_bytes(markers(cuts))
            check(file_sha256(tmp/"mix.pcm") == info["pcm_sha256"], "mix drift")
        for lang in story.LANG:
            path = folder/FILES[lang]
            vf = filters.get(lang)
            if create and not path.exists():
                temp = tmp/FILES[lang]
                encode(temp, folder, tmp, film, vf, keys, options(cuts))
                temp.rename(path)
            print("checking", lang, path.name, flush=True)
            row, qa = verify_media(path, final, film, lang, vf, cues, cuts)
            if lang == "none":
                sound = sound_qa(path, pcm, bank, refs, tracks, cuts)
            media.append(row)
            checks[lang] = qa
            print("verified", lang, row["sha256"], flush=True)
    check(len({x["sha256"] for x in media}) == len({x["source"] for x in checks.values()}) == 3 and
          len({x["aac"] for x in checks.values()}) == len({x["pts"]["pts_sha256"] for x in checks.values()}) == 1 and
          checks["ja"]["signals"]["visible"] == checks["zh"]["signals"]["visible"] == 2350 ==
          sum(story.grid.alpha.first_visible(x["end_ms"])-story.grid.alpha.first_visible(x["start_ms"])
              for x in cues["ja"]) and len(sound["timings"]) == 202, "edition agreement")
    return dict(schema="native416_guide_foreground_v443", family=FAMILY, families=["ac0906", FAMILY], title=TITLE,
                status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", source_media_modified=False,
                publishable=False, human_approved=False, runtime_exact=False, exhaustive=False, strict_no_bgm=True,
                content_type="gameplay_effect", audio_profile="no_bgm", edit_directory=str(root/edit.OUT),
                edit_digest=V442, edit=info, chapters=cuts, media=media, sidecars=sidecars, checks=checks,
                frames=len(film), audio=sound, options=options(cuts), caption_revision="sqb_speaker_r3",
                encoder=subprocess.check_output(["ffmpeg", "-version"]).decode().splitlines()[0])


def previous(root, pins):
    hub = root/watch.hub.HUB
    check(hub.resolve(strict=True) == hub and (hub/"CURRENT_REVIEW").resolve(strict=True) ==
          (hub/"releases"/watch.hub.RELEASE).resolve(strict=True), "unexpected hub")
    old, held, rev, families, before = geo.readback(root, pins, story.OUT, edit.base.backlog.V438,
        ["FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv", "FAMILY_SCOPE.csv", "SUMMARY.json"])
    first = [dict(r, group=int(r["group"])) for r in old]
    history.link(pins, hub/story.NAME, V438)
    check(before["sha256"] == V438 and watch.hub.playlist(first) == (hub/story.NAME).read_bytes()
          and len(first) == 30 and sum(int(x["frame_count"]) for x in first) == 102446, "old queue changed")
    for x in first:
        history.link(pins, Path(x["review_file"]), x["sha256"])
        history.link(pins, Path(x["evidence_path"]), x["evidence_sha256"])
    return hub, first, held, rev, families


def extend(first, held, rev, families, media, proof, digest):
    z = geo.keyed(media, "edition")
    check(set(z) == set(story.LANG) and len({x["sha256"] for x in media}) == 3 and
          all(x["family"] == FAMILY and x["automatic_qa"] == "PASSED" and x["human_status"] == HUMAN and
              x["publish_status"] == STOP and x["audio_profile"] == "no_bgm" and x["frame_count"] == edit.N and
              Path(x["path"]).name == FILES[x["edition"]] for x in media), "new group drift")
    m = z["zh"]
    row = dict(group=41, review_group_id="ac0906_ac0912_primary_guide_v443", family=FAMILY, title=TITLE,
               content_type="gameplay_effect", event_container_count=192, unique_complete_presentation_count=50,
               edition="zh", primary_review=True, evidence_path=str(proof), evidence_sha256=digest,
               review_file=m["path"], source_file=m["path"], link_mode="index_only", samefile=True, fps=m["frame_rate"])
    for k in first[0]:
        if k not in row:
            row[k] = m[k]
    queue = [*first, row]
    prior = geo.keyed(first, "family")
    hold = {x["family"] for x in held}
    banned = {x["sha256"] for x in held} | {x["old_sha256"] for x in rev}
    check(len(held) == 30 and len(hold) == 10 and {int(x["group"]) for x in held} == watch.HOLD and
          [x["group"] for x in queue] == sorted(set(range(1, 42))-watch.HOLD) and
          len({x["sha256"] for x in queue}) == len({x["family"] for x in queue}) == 31 and
          all(x["family"] not in hold | QUARANTINE and x["human_status"] == HUMAN and
              x["publish_status"] == STOP and x["automatic_qa"] == "PASSED" and
              x["audio_profile"] == ("silent" if x["edition"] == "material" else "no_bgm")
              for x in queue) and
          all(x["sha256"] not in banned and not watch.gate.history_hold(x["sha256"]) for x in queue+media),
          "withdrawn or repeated review entry")
    scope = geo.keyed(families, "family")
    check(len(scope) == 116 and {f for f, x in scope.items() if x["status"] == "HOLD"} == hold and
          {f for f, x in scope.items() if x["status"] == "QUARANTINED"} == QUARANTINE and
          {f for f, x in scope.items() if x["status"].startswith("FIRST_WATCH")} == set(prior) and
          all(x["sha256"] == scope[f]["sha256"] and x["review_file"] == scope[f]["path"]
              for f, x in prior.items()), "old family scope mismatch")
    bridge = []
    for family, part, status in (("ac0906", "six foreground actions", "FIRST_WATCH_ACTION_MATTE_REVIEW"),
                                 (FAMILY, "44 panels, 14 results; secondary excluded", "FIRST_WATCH_GUIDE_REVIEW")):
        old = scope[family]
        check(old["status"] == "AUDIENCE_CODE_AUDIT" and not old["sha256"] and not old["path"] and
              old["publish"] == old["human_approved"] == "False", "not an unreviewed family")
        scope[family] = dict(old, path=m["path"], sha256=m["sha256"], status=status)
        bridge.append(dict(group=41, family=family, coverage=part, path=m["path"], sha256=m["sha256"],
                           human_approved=False, publish=False))
    return queue, list(scope.values()), bridge


def payload(root, pins, report, previous_state):
    hub, first, held, rev, families = previous_state
    proof = history.json_bytes(report)
    media = report["media"]
    rows, items, bridge = extend(first, held, rev, families, media, root/OUT/META, sha(proof))
    playlist = watch.hub.playlist(rows)
    counts = Counter(x["status"] for x in items)
    total = sum(int(x["frame_count"]) for x in rows)
    check(counts["CLASSIFICATION_PENDING"] == 18 and counts["AUDIENCE_CODE_AUDIT"] == 51 and
          sum(v for k, v in counts.items() if k.startswith("FIRST_WATCH")) == 32, "inventory")
    summary = dict(playlist=str(hub/NAME), sha256=sha(playlist), previous_playlist=story.NAME,
                   native416_families=counts, first_watch_families=32, review_groups=len(rows),
                   new_groups=1, group=41, new_media=3, languages=Counter(x["edition"] for x in rows),
                   total_frames=total, seconds=total/30, held_groups=sorted(watch.HOLD), quarantine=sorted(QUARANTINE),
                   scope="Primary components only; 50 chapters in one group. Not a device trace or all selectors.",
                   pending_secondary=report["edit"]["deferred"], technical_qa_passed=True,
                   human_approved=False, upload=False, prior_files_changed=0)
    out = edit.base.policy.outputs(summary, pins, FIRST_WATCH=rows, REVISIONS=rev, HOLDS=held,
        FAMILY_SCOPE=items, EDITIONS=media, GROUP_FAMILIES=bridge)
    out[META] = proof
    out.pop("SHA256SUMS.txt")
    hashes = {k: sha(v) for k, v in out.items()}
    hashes.update(report["sidecars"])
    hashes.update({Path(x["path"]).name: x["sha256"] for x in media})
    out["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items())).encode()
    return out, hashes, playlist


def readback(dest, out, hashes):
    check(dest.resolve(strict=True) == dest and not dest.is_symlink() and
          set(p.name for p in dest.iterdir()) == {*hashes, "SHA256SUMS.txt"} and
          all(not (dest/k).is_symlink() and (dest/k).is_file() and file_sha256(dest/k) == h
              for k, h in hashes.items()) and (dest/"SHA256SUMS.txt").read_bytes() == out["SHA256SUMS.txt"],
          "release readback failed")


def run(root, mode):
    pins = {}
    previous_state = previous(root, pins)
    hub = previous_state[0]
    final = root/OUT
    stage = root/(OUT+".staging-r3")
    create = mode == "save" and not final.exists()
    dest = stage if create else final
    if create:
        check(not (hub/NAME).exists(), "playlist already exists")
        stage.mkdir(exist_ok=True)
    check(dest.resolve(strict=True) == dest and not dest.is_symlink(), "unexpected destination")
    if create:
        allowed = set(FILES.values()) | {FAMILY+"__"+k+".srt" for k in ("ja", "zh")}
        check(all(p.is_file() and not p.is_symlink() and p.name in allowed for p in stage.iterdir()),
              "unexpected staging content")
        reuse_none(root, stage)
    info, values = get_edit(root, pins)
    print("edit hash reverified", V442, flush=True)
    report = release(root, dest, create, pins, info, *values)
    artifacts, hashes, playlist = payload(root, pins, report, previous_state)
    if create:
        history.save(dest, artifacts)
        readback(dest, artifacts, hashes)
        check(not final.exists(), "release collision")
        dest.rename(final)
    readback(final, artifacts, hashes)
    if mode == "save":
        watch.publish(hub/NAME, playlist)
    check(not (hub/NAME).is_symlink() and (hub/NAME).read_bytes() == playlist, "playlist drift")
    print(hub/NAME, sha(playlist), sha(artifacts["SHA256SUMS.txt"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
