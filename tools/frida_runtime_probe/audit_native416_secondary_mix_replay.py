"""Reconstruct the exact 06/07/08 editorial audio, distinguish omitted secondary cues from evidence of play."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import repair_ac7210_source_revision as rocket
from . import repair_native416_limiter_clock as limit
from .audit_final_media_history import check, sha

audit, history, geo = rocket.audit, rocket.history, rocket.geo
sec, cap, cz = geo.duo.sec, audit.legacy.dual.cap, audit.cz
OUT = "native416_secondary_mix_replay_v410_20261213"
V409 = "6583E40BB28DFD6BEFB7717DEBDA57F9FB35B4808DB888E2A7EA230D7C87D8E0"
V321 = "5FBC046058A313D267B878C72410B61BA574B56845E70E6628B983A625165C95"
SCOPE = {6: ("ac1101", 29, 20, 2), 7: ("ac7206", 14, 14, 2), 8: ("ac7210", 4, 6, 0)}
SPF = 1600


def overlap(start, end, a, b):
    check(0 <= start < end and 0 <= a < b, "invalid sample span")
    return max(0, min(end, b)-max(start, a))


def route_keys(text):
    items = [tuple(map(int, x.split(":"))) for x in text.split("|")]
    check(all(len(x) == 2 and min(x) >= 0 for x in items) and len(set(items)) == len(items), "invalid DirInfo")
    return {row for row, _ in items}


def prior_mix(q, pins):
    report = geo.pinned(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    doc = report
    for _ in range(2):
        ref = doc["source_evidence"]
        doc = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
        check(doc["family"] == q["family"], "different film")
        if doc["schema"] == "native416_limiter_clock_v316":
            break
    check(doc["schema"] == "native416_limiter_clock_v316" and doc["strict_no_bgm"]
          and not doc["publication_approved"] and not doc["child_local_only_timing_leak_count"]
          and not doc["blocked_p16_p17_p18_leak_count"], "unverified source mix")
    return report, doc


def clock(cue, chapter):
    i, j = chapter["start_frame"]*SPF, chapter["end_frame_exclusive"]*SPF
    start = cue["destination_sample"]
    check(cue["unit"] == chapter["event"] and i <= start < j and start == i+cue["start_sample"],
          "cue outside chapter")
    if cue["bus"] == "VOICE":
        check(cue["basis"] == "parent_frame" and (start-i) % SPF == 0, "voice needs parent grid")
    else:
        check(cue["bus"] == "SE" and cue["basis"] == "event_ms" and
              start-i == cue["original_ms"]*48, "non-SE or incorrect event position")
    return start, j


def reconstruct(group, mix, pins):
    family, voices, effects, excluded = SCOPE[group]
    chapters = mix["chapters"]
    by_id = {x["event"]: x for x in chapters}
    frames = chapters[-1]["end_frame_exclusive"]
    limit.check_grid(chapters, frames)
    check(len(by_id) == len(chapters) and all(k.startswith(family+"_") for k in by_id) and
          len(mix["excluded"]) == excluded and all(x["bus"] == "BGM" and x["disposition"] == "EXCLUDE_BGM"
                                                   for x in mix["excluded"]), "selection drift")
    check(Counter(x["bus"] for x in mix["cues"]) == Counter(VOICE=voices, SE=effects), "cue inventory")
    waveform = np.zeros((frames*SPF, 2), dtype="<f4")
    cache, buses, journal = {}, {}, []
    for c in [*mix["excluded"], *mix["cues"]]:
        sid = int(c["sound_id"])
        check(buses.setdefault(sid, c["bus"]) == c["bus"], "conflicting sound bus")
    for cue in mix["cues"]:
        p = Path(cue["source"])
        check(mix["sources"][str(p)] == cue["sha256"], "cue hash drift")
        history.link(pins, p, cue["sha256"])
        if p not in cache:
            cache[p] = limit.source_wave(p, cue["granule"])
        wave, delta = cache[p]
        i, end = clock(cue, by_id[cue["unit"]])
        used, rule = limit.bounded_length(cue["unit"], cue["request"], cue["bus"], end-i, wave)
        check((len(wave), delta, used, rule) ==
              (cue["granule"], cue["decoder_delta"], cue["samples"], cue["policy"]), "decoder tail drift")
        waveform[i:i+used] += wave[:used]
        journal.append(dict(group=group, event=cue["unit"], bus=cue["bus"], request=cue["request"],
                            sound_id=cue["sound_id"], start=i, end=i+used, samples=used, rule=rule,
                            sha256=cue["sha256"], pcm_sha256=sha(wave[:used])))
    peak = float(np.abs(waveform).max())
    check(peak == mix["raw_peak"] and 0 < peak and min(1., .8/peak) == mix["gain"], "gain drift")
    waveform *= mix["gain"]
    check(sha(waveform) == mix["pcm_sha256"], "master mismatch")
    return waveform, by_id, journal, buses


def verify_tracks(group, report, doc, q, pins, pcm):
    versions, digests = [], set()
    check({m["edition"] for m in report["media"]} == set(rocket.top.LANG) and
          len(report["media"]) == 3, "edition inventory")
    for media in report["media"]:
        path, lang = Path(media["path"]), media["edition"]
        history.link(pins, path, media["sha256"])
        aac = cap.stream_sha(path, "a:0")
        check(aac == report["checks"][lang]["aac"] == doc["checks"][lang]["aac_sha256"] and
              media["frame_count"]*SPF == len(pcm), "different audio or duration")
        digests.add(aac)
        versions.append(dict(group=group, edition=lang, path=str(path), sha256=media["sha256"], aac=aac))
    check(len(digests) == 1 and q["sha256"] == next(m["sha256"] for m in versions
                                                   if m["edition"] == q["edition"]), "different queue audio")
    path = Path(q["review_file"])
    history.link(pins, path, q["sha256"])
    decoded = limit.audio(path)
    score = limit.similarity(pcm, decoded, doc["mix"]["chapters"])
    check(sha(decoded) == doc["audio_check"]["decoded_sha256"] and
          abs(score-doc["audio_check"]["min_cosine"]) < 1e-9, "changed AAC decode")
    return versions, decoded, score


def candidate(site, event, asset, held, chapter, journal, track, pins):
    req = site["request"]
    key = site["event"]
    check(key == event["event"] == chapter["event"] == held["event"] and
          held["auto_add"] == "False" and held["request"] == req and held["host"] == site["host"] and
          held["sha256"] == asset["sha256"] and int(site["sound_id"]) == asset["sound_id"] and
          site["bus"] == asset["bus"] == "SE", "different secondary request")
    history.link(pins, Path(asset["path"]), asset["sha256"])
    wave = limit.audio(Path(asset["path"]))
    check(len(wave) == asset["samples"] and all(str(x["request"]) != req and
          x["sound_id"] != asset["sound_id"] and x["sha256"] != asset["sha256"] and
          x["pcm_sha256"] != sha(wave) for x in journal), "cue already present, review alias")
    i = chapter["start_frame"]*SPF+int(site["sample"])
    j = i+len(wave)
    cut_end = (chapter["start_frame"]+int(site["cut_offset"])+int(site["cut_frames"]))*SPF
    end = chapter["end_frame_exclusive"]*SPF
    check(i == int(held["sample"]) and int(site["sample"]) == int(site["frame"])*SPF and
          0 <= i < cut_end <= end and j <= end, "candidate crosses editorial boundary")
    score = sec.match_position(wave, track, i, 8000)
    check(score and float(held["cosine"]) == score["cosine"] and int(held["lag"]) == score["lag"],
          "historical window drift")
    conflicts = []
    for c in journal:
        count = overlap(i, j, c["start"], c["end"])
        if count:
            check(c["event"] == key, "cross-event overlap")
            conflicts.append(dict(group=c["group"], event=key, request=req, with_bus=c["bus"],
                                  with_request=c["request"], samples=count, seconds=round(count/48000, 6)))
    over = max(0, j-cut_end)
    post_peak = float(np.abs(wave[cut_end-i:]).max(initial=0))
    return dict(group=held["group"], event=key, request=req, sound_id=asset["sound_id"],
                scene=site["scene"], host=site["host"], routes=event["routes"], relative_frame=site["frame"],
                start_frame=i//SPF, start=i, end=j, beyond_visual=over, beyond_visual_peak=post_peak,
                remaining=end-j, cosine=score["cosine"], lag=score["lag"], sha256=asset["sha256"],
                in_base_as_separate_cue=False, actual_playback_known=False, auto_add=False), conflicts


def audit_mixes(root):
    pins, groups, versions, ledger, pending, conflicts = {}, [], [], [], [], []
    queue, = audit.signed(root, pins, rocket.OUT, V409, "FIRST_WATCH.csv")
    holds, = geo.readback(root, pins, sec.OUT, V321, ["HOLDS.csv"])
    assets, sites, events = geo.readback(root, pins, cz.sc.OUT, cz.V320, ["SOURCES.json", "SECONDARY.csv", "EVENTS.csv"])
    for group, (family, voices, effects, excluded) in SCOPE.items():
        q, = [x for x in queue if int(x["group"]) == group and x["family"] == family]
        report, doc = prior_mix(q, pins)
        mix = doc["mix"]
        pcm, chapters, journal, buses = reconstruct(group, mix, pins)
        files, track, score = verify_tracks(group, report, doc, q, pins, pcm)
        ledger.extend(journal)
        versions.extend(files)
        selected = [x for x in sites if x["event"] in chapters]
        for site in selected:
            req, event = site["request"], site["event"]
            check(req in ("947", "1040"), "unclassified secondary sound")
            held, = [x for x in holds if x["event"] == event and x["request"] == req]
            info, = [x for x in events if x["event"] == event]
            check(held["aac_sha256"] == files[0]["aac"], "control is not the same mix")
            item, overlaps = candidate(site, info, assets[req], held, chapters[event], journal, track, pins)
            pending.append(item)
            conflicts.extend(overlaps)
            check(buses.setdefault(item["sound_id"], "SE") == "SE", "bus conflict")
        # Reuse the verified build and actual SoundDivide data; do not infer buses from filenames.
        path, = [Path(k) for k in mix["sources"] if k.endswith("libGameProc.so")]
        history.link(pins, path, mix["sources"][str(path)])
        build_id, table = limit.mix.read_sound_divide_values(path, set(buses))
        check(build_id == "a1aceffc5be1f2380cdcd9af4d8f9764ac2bf40b" and
              all(limit.mix.VOLUME_BUS[table[k]] == bus for k, bus in buses.items()), "sound bus mismatch")
        groups.append(dict(group=group, family=family, chapters=len(chapters), voice=voices, se=effects,
                           bgm_excluded=excluded, pcm_sha256=sha(pcm), decoded_sha256=sha(track),
                           min_cosine=score, pending=len(selected), bus_ids=len(buses)))
    by_event = {x["event"]: x for x in pending}
    check(set(by_event) == {"ac1101_003", "ac1101_005", "ac7210_004"} and len(pending) == 3 and
          not route_keys(by_event["ac1101_003"]["routes"]) & route_keys(by_event["ac1101_005"]["routes"]),
          "unexpected branch combination")
    summary = dict(verified_editions=len(versions), pcm_exact_groups=len(groups), primary_cues=len(ledger),
                   by_bus=dict(Counter(x["bus"] for x in ledger)), bgm_excluded=sum(x["bgm_excluded"] for x in groups),
                   pending_separate_sounds=len(pending), pending_groups=[6, 8], overlaps=len(conflicts),
                   minimum_chapter_cosine=min(x["min_cosine"] for x in groups),
                   conclusion="Exact editorial PCM, no proof of secondary playback, gain or stop. No remix.",
                   changed_media=0, playlist=rocket.NAME, approved=False, upload=False)
    return audit.legacy.br.speech.previous.policy.outputs(summary, pins, GROUPS=groups, MEDIA=versions,
                                                         CUES=ledger, PENDING=pending, OVERLAPS=conflicts)


def run(root, mode):
    out = audit_mixes(root)
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "audit drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
