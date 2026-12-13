"""One review-only ac5101 edit: original card layers, all ten transformations and all 25 results."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac5101_card_composition as card
from . import build_ac7108_story_review as prior
from .audit_final_media_history import check, file_sha256, sha

old, geo, history = card.transformations, card.geo, card.history
base, audit, watch = old.base, old.audit, old.watch
OUT = "native416_ac5101_draw_review_v432_20261214"
NAME = "REVIEW_v432_29groups.m3u8"
TITLE = "十人光卡、变身与各档结果（分章合集）_ac5101"
FILE = TITLE+"__none.mp4"
V427 = "B446478912DD0ADBE09E154A5D6E9EBD6AA82AE1CCF4E4DC99FA61CB9119DF43"
V430 = "920A127C0278339C7329212F116916AC6F5920ECD5D13C3C7D5132578E2D68E6"
OLD = "BCD20A3807F257D84A89C4524B90A2583033405D8971D99B34FBDDD3D72A3088"
SPF, CARD, N = base.SPF, 7553, base.N+7553
TOTAL = 90709+CARD
RAMP = 192
SCOPE = "FIRST_WATCH_CARD_COMPOSITE_REVIEW"
QUARANTINE = {"ac0921", "ac6003", "ac6004", "ac6005", "ac7204"}


def cycles(plan, n):
    """Prove that the remaining ticks superpose already shown loops; no newly signalled clip."""
    if n == 360:
        check(list(plan) == ["base", "line", "entry"], "expected entry")
        return 0
    check(n == 175 and list(plan) == ["base", "line", "result", "effect", "flash"], "wrong result")
    for role, frames in plan.items():
        check(len(frames) == 360, "short clock")
        for j in range(n, 360):
            if role in ("line", "flash"):
                check(frames[j] is None, "unresolved late layer")
            else:
                start, period = {"base": (0, 120), "result": (85, 90), "effect": (82, 60)}[role]
                k = start+(j-start) % period
                check(k < n and frames[j] and frames[j] == frames[k], "late clip, not loop")
    return 360-n


def card_program(root, pins):
    summary, signed = geo.readback(root, pins, card.OUT, V430, ["SUMMARY.json", "SEGMENTS.csv"])
    route, proof = geo.readback(root, pins, card.card.OUT, card.cv.V423, ["DIRINFO.csv", "SUMMARY.json"])
    check((proof["events"], proof["voice_requests"], proof["bgm_requests"], proof["z2d_sound_calls"],
           proof["se_events"], proof["default_name_misses"]) == (35, 0, 0, 0, 35, 60) and
          proof["default_schedule_only"] and not proof["runtime_observed"], "wrong card input")
    plans, bank, lookup, rows, waves, routes, titles, _ = card.read_sources(root, pins)
    check(routes == route and len(signed) == len(rows) == 35, "route drift")
    groups = card.group_map(routes, titles, rows)
    retained, all_covered, payload, phases = set(), set(), {}, []
    for x, seg in zip(rows, signed, strict=True):
        e, n, req = x["event"], x["source_prefix"], x["request"]
        p = plans[e]
        tail = cycles(p, n)
        k, donor = int(seg["shared_frames"]), seg["shared_with"]
        check(e == seg["event"] and x["role"] == seg["role"] and req == seg["request"] and
              0 <= k < n == int(seg["source_frames"]) and x["se_signal_frames"] <= n, "invalid card")
        # Source addresses need not have the same file names. Compare full YUV+matte content.
        for frames in p.values():
            all_covered.update(v for v in frames if v)
            retained.update(v for v in frames[k:n] if v)
        image, _ = card.render(p, bank, n)
        video = card.layered.entry.rev.convert(image, "rgb24", "yuv420p", card.PIXELS)
        wave, discarded = card.sound_prefix(waves[req], n)
        if k:
            check(donor in payload and not int(payload[donor][2]["shared_frames"]) and
                  card.cv.stack_keys(p, lookup)[:k] == card.cv.stack_keys(plans[donor], lookup)[:k] and
                  np.array_equal(video[:k], payload[donor][0][:k]) and
                  np.array_equal(wave[:k*SPF], payload[donor][1][:k*SPF]), "wrong donor")
        else:
            check(not donor, "unexpected donor")
        check(sha(video[k:]) == seg["picture_sha256"] and sha(wave[k*SPF:]) == seg["sound_sha256"]
              and int(seg["omitted_exact_zero"]) == discarded and int(seg["samples"]) == len(wave)-k*SPF,
              "different card reconstruction")
        payload[e] = video[k:], wave[k*SPF:], seg
        phases.append(dict(event=e, parent_ticks=360, first_pass=n, shared=k, retained=n-k,
                           excluded_loop_combinations=tail, omitted_exact_zero=discarded,
                           signal=x["signal"], signal_frame=x["trigger"], runtime_verified=False))
    def contents(keys):
        return {lookup[src][i] for src, i in keys if lookup[src][i]}
    check(len(all_covered) == 6832 and retained <= all_covered and contents(retained) == contents(all_covered)
          and sum(x["excluded_loop_combinations"] for x in phases) == 4625 and
          sum(x["retained"] for x in phases) == CARD and sum(x["shared"] for x in phases) == 422,
          "lost decoded content")
    source = dict(seen=len(all_covered), addressed_after_edit=len(retained), distinct_nonempty=len(contents(retained)),
                  shared_equivalent_addresses=len(all_covered-retained), omitted_loop_combinations=4625)
    check(sha(np.concatenate([v for v, s, q in payload.values()])) == summary["video_sha256"] and
          sha(np.concatenate([s for v, s, q in payload.values()])) == summary["pcm_sha256"], "A/V manifest changed")
    return groups, routes, payload, phases, source


def arrangement(group, person, cards):
    # Weak results do not accompany a transformation. Put untransformed alternatives first,
    # then the transformation and its strong result, not a simulated single playthrough.
    event, entry = person["event"], group["entry"]
    results = group["results"]
    check(event == group["transformation"] and entry == person["entry"] and
          results[-2:] == [person["result_a"], person["result_b"]] and
          [cards[k][2]["request"] for k in results] in (["1527", "1528", "1529"], ["1528", "1529"]) and
          cards[entry][2]["request"] == "1513", "unproven transformation or result")
    return [entry, *results[:-1], event, results[-1]]


def scaled(wave, gain, skipped):
    check(skipped in (0, 52, 53) and wave.ndim == 2 and wave.shape[1] == 2 and
          len(wave) > RAMP and 0 < gain <= 1 and np.isfinite(wave).all(), "bad card mix")
    out = wave * np.float32(gain)
    if skipped:
        # Cut in the middle of the repeated effect. No time shift and no hard step from silence.
        out[:RAMP] *= (np.arange(1, RAMP+1, dtype=np.float32)/RAMP)[:, None]
    return out


def anthology(root, pins):
    groups, routes, cards, phases, source = card_program(root, pins)
    raw, film, audio, people, levels = base.build(root)
    check(sha(raw["SHA256SUMS.txt"]) == old.V420 and levels["movie_audio"] == "CRIMANA_AUDIO_TRACK_OFF"
          and not levels["voice_requests"] and levels["event_effects"] == 20 and not levels["max_shared"] and
          sha(film) == levels["film_sha256"] and sha(audio) == levels["pcm_sha256"], "wrong transformation")
    for k, v in raw.items():
        history.link(pins, root/base.OUT/k, sha(v))
    registry = geo.pinned(pins, base.six.TOOL/"speaker_display_registry_v1.json", old.REGISTRY)
    _, original = old.index(people, registry["speakers"])
    check(history.csv_bytes(original) == (root/old.OUT/"CHAPTERS.csv").read_bytes(), "prior timeline")
    frames = np.empty((N, *card.PIXELS), np.uint8)
    pcm = np.empty((N*SPF, 2), "<f4")
    cursor = 0
    chapters, segments, metadata = [], [], [";FFMETADATA1"]
    for i, (g, person, mark) in enumerate(zip(groups, people, original, strict=True), 1):
        title, begin = g["title"], cursor
        check(mark["title"] == title and mark["event"] == person["event"], "chapter identity")
        for e in arrangement(g, person, cards):
            if e == person["event"]:
                a, b = person["start_frame"], person["end_frame_exclusive"]
                v, s = film[a:b], audio[a*SPF:b*SPF]
                role, request, shared, donor = "transformation", "1515|"+str(person["request"]), 0, ""
                transform_start = cursor
                check(sha(v) == person["display_sha256"], "wrong person")
            else:
                v, wave, seg = cards[e]
                request, role = seg["request"], seg["role"]
                shared, donor = int(seg["shared_frames"]), seg["shared_with"]
                s = scaled(wave, levels["gain"], shared)
                check(not shared or (role == "entry" and not np.any(pcm[cursor*SPF-1024:cursor*SPF])),
                      "shared prefix is not adjacent to silence")
            end = cursor+len(v)
            check(cursor < end <= N and len(s) == len(v)*SPF and np.any(s), "segment size or silence")
            frames[cursor:end] = v
            pcm[cursor*SPF:end*SPF] = s
            segments.append(dict(chapter=i, title=title, event=e, role=role, requests=request,
                                 start_frame=cursor, end_frame_exclusive=end, first_sample=cursor*SPF,
                                 end_sample_exclusive=end*SPF, shared_with=donor, shared_frames=shared,
                                 attack_samples=RAMP if shared else 0, video_sha256=sha(v), pcm_sha256=sha(s)))
            cursor = end
        chapters.append(dict(title=title, ja=mark["ja"], start_frame=begin, end_frame_exclusive=cursor,
                             entry=g["entry"], transformation=person["event"], transformation_start=transform_start,
                             results="|".join(g["results"]), dirinfo_rows="|".join(map(str, g["rows"]))))
        metadata += ["[CHAPTER]", "TIMEBASE=1/30", f"START={begin}", f"END={cursor}", "title="+title]
    check(cursor == N and len(segments) == 45 and len({q["video_sha256"] for q in segments}) == 45 and
          len({q["event"] for q in segments}) == 45 and np.isfinite(pcm).all() and
          .79999 <= np.abs(pcm).max() <= .800001, "invalid or duplicated A/V")
    mapping = references(routes, segments)
    source.update(gain=levels["gain"], movie_audio=levels["movie_audio"], total_samples=len(pcm),
                  frames=N, film_sha256=sha(frames), pcm_sha256=sha(pcm), transform_frames=base.N,
                  cropped_shared_frames=422, attack_applied=8, voice=0, bgm=0, effects=55)
    return frames, pcm, ("\n".join(metadata)+"\n").encode(), chapters, segments, people, mapping, phases, source


def references(routes, segments):
    index = geo.keyed(segments, "event")
    rows = []
    for route in routes:
        check(route["entry"] in index, "unmapped card entry")
        entry = index[route["entry"]]
        row = dict(row=int(route["row"]), chapter=entry["chapter"])
        for role in ("entry", "transformation", "result"):
            e = route[role]
            check((not e and role == "transformation") or (e in index and index[e]["role"] == role
                  and index[e]["chapter"] == entry["chapter"]), "route crosses chapters")
            row[role] = e
            row[role+"_frame"] = index[e]["start_frame"] if e else ""
        rows.append(row)
    usage = Counter(x[role] for x in routes for role in ("entry", "transformation", "result") if x[role])
    check(set(usage) == set(index) and sum(usage.values()) == 110 and [x["row"] for x in rows] == list(range(45))
          and Counter(x["role"] for x in segments) == dict(entry=10, transformation=10, result=25),
          "lost route or presentation")
    return rows


def encoder_plan(segments, people):
    """Relocate v422 protective zones without leaking them across inserted result segments."""
    spans = []
    where = geo.keyed(segments, "event")
    for p in people:
        q = where[p["event"]]
        a, b = p["start_frame"], p["end_frame_exclusive"]
        check(q["role"] == "transformation" and q["end_frame_exclusive"]-q["start_frame"] == b-a,
              "transformation clock drift")
        spans.append((a, b, q["start_frame"]-a))
    opts = list(old.OPTIONS)
    # At the start of the mux the dense req1513 attack degraded at 192k.
    # Keep the same AAC codec, timing and gain, but also test each of its ten seconds.
    opts[opts.index("-b:a")+1] = "256k"
    i = opts.index("-x264-params")+1
    zones = []
    for z in opts[i].removeprefix("zones=").split("/"):
        left, right, q = z.split(",")
        first, stop = int(left), int(right)+1
        samples = 0
        for a, b, shift in spans:
            u, v = max(first, a), min(stop, b)
            if u < v:
                zones.append((u+shift, v-1+shift, q))
                samples += v-u
        check(samples == stop-first, "zone gap")
    opts[i] = "zones="+"/".join(f"{a},{b},{q}" for a, b, q in sorted(zones))
    protected, = [3779+s for a, b, s in spans if a <= 3779 < b]
    intra = {x["start_frame"] for x in segments} | {protected}
    check(len(intra) == 46, "unbound keyframe")
    return opts, sorted(intra)


def encode(folder, frames, pcm, meta, opts, keys):
    with TemporaryDirectory(dir=folder.parent, prefix="draw_tmp_") as td:
        sound, cues = Path(td)/"se.f32le", Path(td)/"chapters.ffmeta"
        pcm.tofile(sound)
        cues.write_bytes(meta)
        check(file_sha256(sound) == sha(pcm) and cues.read_bytes() == meta, "temporary inputs changed")
        times = ",".join(f"{i/30:.9f}" for i in keys)
        cmd = [*old.rocket.READ, "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", str(sound),
               "-f", "ffmetadata", "-i", str(cues), "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "2",
               "-map_chapters", "2", "-vf", "setsar=1", "-force_key_frames", times, *opts, str(folder/FILE)]
        subprocess.run(cmd, input=memoryview(frames).cast("B"), check=True, timeout=480)


def playback(path, chapters, keys):
    raw = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_chapters",
                                   "-show_entries", "stream=time_base:packet=pts,flags:chapter:chapter_tags=title",
                                   "-of", "json", str(path)], timeout=90)
    probe = json.loads(raw)
    tick = Fraction(probe["streams"][0]["time_base"])
    found = {p["pts"]*tick*30 for p in probe["packets"] if "K" in p["flags"]}
    old.check_index(chapters, probe["chapters"], found)
    check(set(keys) <= found, "missing keyframe")
    return probe["chapters"]


def vision(ref, dec, segments, people):
    stats = {}
    by_event = geo.keyed(people, "event")
    for q in segments:
        a, b, e = q["start_frame"], q["end_frame_exclusive"], q["event"]
        item = audit.fidelity.compare(ref[a:b], dec[a:b])
        lost = audit.lost(ref[a:b], dec[a:b], a)
        if q["role"] == "transformation":
            p = by_event[e]
            offsets = range(p["loop"], b-a, p["period"])
        elif q["role"] == "result":
            offsets = [13, 30, 82, 85, 120, 142]
        else:
            offsets = [v-q["shared_frames"] for v in (109, 120, 240, 289)]
        edges = []
        for j in ([a] if a else [])+[a+t for t in offsets]:
            check(0 < j < b, "edge out of range")
            edges.append(dict(frame=j, **audit.fidelity.compare(ref[j-1:j+1], dec[j-1:j+1])))
        stats[e] = dict(**item, edges=edges, lost=lost)
    bad = {k: (v["mean"], v["peak"], v["yuv_mean"], v["ambiguous"], v["visible"], v["lost"][:12])
           for k, v in stats.items() if not (
               v["collapsed"] == v["ambiguous"] == 0 and not v["lost"] and v["visible"] > 0 and
               v["mean"] < .6 and v["peak"] < 1.3 and v["yuv_mean"] < 1.6 and
               all(not x["collapsed"] and not x["ambiguous"] for x in v["edges"]))}
    check(not bad, f"check motion/quality: {bad}")
    return stats


def first_effect(x, y):
    check(x.shape == y.shape == (SPF*360, 2), "wrong first card duration")
    spans = [dict(start_frame=i, end_frame_exclusive=i+30) for i in range(0, 300, 30)]
    scores = [base.six.limit.similarity(x, y, [s]) for s in spans]
    check(min(scores) > .98, "weak first effect attack")
    return scores


def sound_check(pcm, decoded, segments, people):
    limit = base.six.limit
    check(np.isfinite(decoded).all() and np.abs(decoded).max() < 1 and
          len(pcm) <= len(decoded) <= len(pcm)+1024, "audio shape or clipping")
    transformed, scores, silent = [], {}, {}
    for q in segments:
        a, b, e = q["first_sample"], q["end_sample_exclusive"], q["event"]
        x, y = pcm[a:b], decoded[a:b]
        check(np.any(x), "lost effect")
        scores[e] = limit.similarity(x, y, [dict(start_frame=0, end_frame_exclusive=len(x)//SPF)])
        if q["role"] == "transformation":
            transformed.append(slice(a, b))
        else:
            expected = card.card.SOUND[q["requests"]][2]-q["shared_frames"]*SPF
            check(expected == np.flatnonzero(x.any(axis=1))[-1]+1, "effect length")
            peak = float(np.abs(y[expected+1024:-1024]).max(initial=0))
            check(peak < .002, "audio in silent region")
            silent[e] = dict(signal_samples=expected, padding_samples=len(y)-expected, padding_peak=peak)
    prior_mix, prior_decode = (np.concatenate([x[v] for v in transformed]) for x in (pcm, decoded))
    check(len(scores) == 45 and len(silent) == 35 and min(scores.values()) > .98, f"weak effect: {scores}")
    check(segments[0]["requests"] == "1513" and not segments[0]["shared_frames"], "wrong opening")
    return dict(similarity=scores, peak=float(np.abs(decoded).max()), decoded_sha256=sha(decoded), silent=silent,
                first_seconds=first_effect(pcm[:SPF*360], decoded[:SPF*360]),
                transformations=old.sound_check(prior_mix, prior_decode, people))


def edition(path, root, frames, pcm, chapters, segments, people, keys):
    check(path.name == FILE and not path.is_symlink() and path.resolve(strict=True).parent == path.parent.resolve(),
          "not a local edition")
    qa = old.legacy.dual.probe(path, N)
    check(abs(qa["media"]["duration_seconds"]-N/30) < .001, "duration")
    qa["bookmarks"] = playback(path, chapters, keys)
    qa["se"] = sound_check(pcm, base.six.limit.audio(path), segments, people)
    print("minimum cosine", min(qa["se"]["similarity"].values()), flush=True)
    decoded = old.legacy.decode(path, N)
    qa["video"] = vision(frames, decoded, segments, people)
    qa["decoded_sha256"] = sha(decoded)
    row = dict(edition="none", path=str(root/OUT/FILE), sha256=qa.pop("sha256"), **qa.pop("media"),
               bytes=path.stat().st_size, human_status=old.HUMAN, automatic_qa="PASSED",
               audio_profile="no_bgm", publish_status=old.STOP)
    return row, qa


def replace(queue, held, revisions, families, row, evidence, digest):
    check(row["edition"] == "none" and row["frame_count"] == N and row["automatic_qa"] == "PASSED" and
          row["audio_profile"] == "no_bgm" and row["publish_status"] == old.STOP and
          row["human_status"] == old.HUMAN, "not a review item")
    original, = [x for x in queue if x["group"] == 38]
    check(original["family"] == base.FAMILY and original["sha256"] == OLD and
          int(original["frame_count"]) == base.N and original["edition"] == "none", "not the signed v422")
    new = dict(original, review_group_id="ac5101_card_edit_native416_v432", title=TITLE, event_container_count=45,
               unique_complete_presentation_count=45, evidence_path=str(evidence), evidence_sha256=digest,
               review_file=row["path"], source_file=row["path"], fps=row["frame_rate"])
    new.update({k: row[k] for k in row.keys() & original.keys()})
    rows = [new if x["group"] == 38 else x for x in queue]
    revised = [*revisions, dict(group=38, family=base.FAMILY, old_path=original["review_file"], old_sha256=OLD,
                    replacement=row["path"], sha256=row["sha256"], frame_delta=CARD,
                    reason="CARD_ENTRIES_AND_RESULTS_FIRST_PASS_EDIT", approval=False, publish=False)]
    exclude = {x["sha256"] for x in held} | {x["old_sha256"] for x in revised}
    names = geo.keyed(rows, "family")
    check(len(held) == 30 and {int(x["group"]) for x in held} == watch.HOLD and
          not set(names).intersection(QUARANTINE | {x["family"] for x in held}) and
          len(set(x["sha256"] for x in rows)) == len(names) == 29 and
          [x["group"] for x in rows] == sorted(set(range(1, 40))-watch.HOLD) and
          sum(int(x["frame_count"]) for x in rows) == TOTAL and
          all(x["sha256"] not in exclude and not watch.gate.history_hold(x["sha256"]) and
              x["human_status"] == old.HUMAN and x["automatic_qa"] == "PASSED" and x["publish_status"] == old.STOP
              and x["audio_profile"] == ("silent" if x["edition"] == "material" else "no_bgm") for x in rows),
          "ineligible group")
    inventory = []
    for q in families:
        f = q["family"]
        if f == base.FAMILY:
            check(q["status"] == "FIRST_WATCH_TRANSFORMATIONS_ONLY" and q["sha256"] == OLD and
                  q["path"] == original["review_file"], "unexpected earlier coverage")
            q = dict(q, path=row["path"], sha256=row["sha256"], status=SCOPE)
        if f in names:
            check(q["path"] == names[f]["review_file"] and q["sha256"] == names[f]["sha256"]
                  and q["human_approved"] == q["publish"] == "False", "incorrect file or human state")
        inventory.append(q)
    counts = Counter(x["status"] for x in inventory)
    check(len(geo.keyed(inventory, "family")) == 116 and
          {q["family"] for q in inventory if q["status"] in ("FIRST_WATCH", SCOPE)} == set(names) and
          {q["family"] for q in inventory if q["status"] == "QUARANTINED"} == QUARANTINE and
          {q["family"] for q in inventory if q["status"] == "HOLD"} == {x["family"] for x in held} and
          counts == {SCOPE: 1, "FIRST_WATCH": 28, "CLASSIFICATION_PENDING": 18,
                     "HOLD": 10, "QUARANTINED": 5, "AUDIENCE_CODE_AUDIT": 54}, "scope drift")
    return rows, revised, inventory, counts


def build(root, dest, create):
    pins = {}
    first, held, revisions, summary, families = audit.signed(root, pins, prior.OUT, V427,
        "FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv", "SUMMARY.json", "FAMILY_SCOPE.csv")
    queue = [dict(x, group=int(x["group"])) for x in first]
    playlist = root/watch.hub.HUB/prior.NAME
    history.link(pins, playlist, summary["sha256"])
    check(watch.hub.playlist(queue) == playlist.read_bytes() and summary["pending_card_events"] == 35,
          "previous queue")
    for q in queue:
        history.link(pins, Path(q["review_file"]), q["sha256"])
        history.link(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    frames, pcm, meta, chapters, segments, people, mapping, phases, source = anthology(root, pins)
    options, keys = encoder_plan(segments, people)
    check(source["film_sha256"] == "C4A2F4CE294EA8E88DB167A252BFF91C2564B74B78221CA3A0264BB741FDBC80" and
          source["pcm_sha256"] == "72A00A4F073688E036FA5ECA10D53782E90DBF9F45C6C622DC78AF2F821F5C60" and
          sha(meta) == "981B946D4BFCD69EFCEA41FFD48873679F181262A9E2E6EB46C493D50CC1C389", "preflight drift")
    print("composition", len(mapping), "routes", len(segments), "segments", len(chapters), "chapters",
          N, "frames", len(pins), "inputs", flush=True)
    if dest is None:
        return
    if create:
        encode(dest, frames, pcm, meta, options, keys)
    row, qa = edition(dest/FILE, root, frames, pcm, chapters, segments, people, keys)
    proof = history.json_bytes(dict(schema="native416_ac5101_v432", family=base.FAMILY, content_type="gameplay_effect",
        status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", human_approved=False, publishable=False,
        source_media_modified=False, runtime_exact=False, audio_profile="no_bgm", strict_no_bgm=True,
        source_evidence=dict(path=str(root/card.OUT/"SHA256SUMS.txt"), sha256=V430),
        transformations=dict(path=str(root/base.OUT/"SHA256SUMS.txt"), sha256=old.V420),
        script_lf_sha256=sha(Path(__file__).read_bytes().replace(b"\r\n", b"\n")), media=[row], checks={"none": qa},
        frames=N, chapters=chapters, captions=[], options=options, intra=keys, mix=source,
        scope="All 45 distinct events once; result first cycles, not all phase combinations or a native session",
        assumptions=["successful screen blend", "no remap of 60 unmatched references", "no TG1/TG2 interruption"],
        playback_verified=False, full_phase_coverage=False, missing_name_references=60, approved=False,
        encoder=subprocess.check_output(["ffmpeg", "-version"]).decode().splitlines()[0]))
    rows, revised, inventory, counts = replace(queue, held, revisions, families, row,
                                              root/OUT/"PRODUCTION_VERIFICATION.json", sha(proof))
    data = watch.hub.playlist(rows)
    report = dict(review_groups=len(rows), playlist=str(root/watch.hub.HUB/NAME), sha256=sha(data),
                  total_frames=TOTAL, seconds=TOTAL/30, languages=Counter(q["edition"] for q in rows),
                  changed_from_v427=[38], prior_files_changed=0, native416_families=counts,
                  changed_from_v23=summary["changed_from_v23"], held_groups=sorted(watch.HOLD),
                  separate_pending_effect_audit=[6], pending_card_events=0, card_events_pending_device=35,
                  unverified_remaps=60, approved=False, upload=False)
    out = old.legacy.br.speech.previous.policy.outputs(report, pins, FIRST_WATCH=rows, HOLDS=held,
            REVISIONS=revised, FAMILY_SCOPE=inventory, EDITIONS=[row], CHAPTERS=chapters, SEGMENTS=segments,
            DIRINFO=mapping, PHASES=phases)
    out["PRODUCTION_VERIFICATION.json"] = proof
    hashes = {k: sha(v) for k, v in out.items() if k != "SHA256SUMS.txt"}
    hashes[FILE] = row["sha256"]
    out["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items())).encode("utf8")
    if create:
        history.save(dest, out)
    check(set(p.name for p in dest.iterdir()) == set(hashes) | {"SHA256SUMS.txt"} and
          all(not p.is_symlink() for p in dest.iterdir()) and all(file_sha256(dest/k) == v for k, v in hashes.items())
          and all((dest/k).read_bytes() == v for k, v in out.items()), "altered artifacts")
    print("sums", sha(out["SHA256SUMS.txt"]), "playlist", sha(data), "movie", row["sha256"], flush=True)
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
        with TemporaryDirectory(dir=root, prefix="draw_revision_") as tmp:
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
