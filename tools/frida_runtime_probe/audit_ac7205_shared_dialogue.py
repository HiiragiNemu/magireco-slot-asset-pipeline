"""Prove repeated units within the held news edit without equating two different sound mixes."""
from collections import defaultdict
from pathlib import Path

import numpy as np

from . import audit_ac7205_news_paths as news
from .repair_ac1101_dual_stream import first_visible
from .audit_final_media_history import check, sha

geo, history, policy = news.geo, news.history, news.policy
OUT = "native416_ac7205_shared_dialogue_v366_20261213"
V365 = "7F3A36E36A3861AE68B6210EC994B745C3BF1F64F7BA2853CFC6DB6F6D834A5A"
INTRO = "ac7205_007"
SAMPLES = 1600


def clips(doc, pins):
    check(doc["video_extension_policy"] == "hold_last_frame" and
          doc["native_dimensions"] == {"width": 416, "height": 232}, "different legacy plan")
    frames = []
    for i, c in enumerate(doc["clips"]):
        n = c["source_frame_count"]
        check(c["order"] == i and n == c["authored_layer_frame_count"] and n > 0
              and round(c["event_start_ms"]*30/1000) == len(frames)
              and round(c["event_end_ms"]*30/1000) == len(frames)+n, "nonlinear edit")
        digest = history.link(pins, Path(c["path"]), c["source_sha256"])
        frames.extend((digest, j) for j in range(n))
    check(0 < len(frames) <= doc["render_frame_count"], "empty or truncated edit")
    return frames + [frames[-1]]*(doc["render_frame_count"]-len(frames))


def repeats(cues):
    """Group voices by verified OGG, not actor, text or family name."""
    groups = defaultdict(list)
    for u in cues:
        if u["bus"] == "VOICE":
            groups[u["sha256"]].append(u)
    result = []
    for items in groups.values():
        if len(items) == 1:
            continue
        check(len(items) == 2, "unexpected voice multiplicity")
        first, second = sorted(items, key=lambda u: -u["start_sample"])
        check(first["request"] == second["request"] and first["samples"] == second["samples"]
              and first["unit"] != second["unit"] and first["start_sample"] > second["start_sample"]
              and (first["start_sample"]-second["start_sample"]) % SAMPLES == 0, "not a common aligned voice")
        result.append((first, second))
    return sorted(result, key=lambda pair: pair[0]["unit"])


def compare_se(cues, long_event, short_event, offset):
    def table(e):
        sub = [x for x in cues if x["unit"] == e and x["bus"] == "SE"]
        check(len(sub) == len({x["request"] for x in sub}), "ambiguous SE")
        return {x["request"]: x for x in sub}

    a, b = table(long_event), table(short_event)
    check(set(a)-set(b) == {"10390"} and b and set(b) <= set(a), "alternate sound content")
    check(a["10390"]["start_sample"] == 0 and a["10390"]["samples"] > offset, "no overlapping intro")
    rows = []
    for key in sorted(b):
        x, y = a[key], b[key]
        check(x["sha256"] == y["sha256"], "SE identity conflict")
        rows.append(dict(prefixed=long_event, direct=short_event, request=key, sha256=x["sha256"],
                         after_align_samples=x["start_sample"]-offset-y["start_sample"],
                         length_delta_samples=x["samples"]-y["samples"],
                         intro_overlap_samples=a["10390"]["samples"]-offset))
    return rows


def frame_of(stamp):
    hours, minutes, tail = stamp.split(":")
    seconds, ms = tail.split(",")
    check(len(ms) == 3 and 0 <= int(minutes) < 60 and 0 <= int(seconds) < 60 and 0 <= int(ms) < 1000,
          "invalid subtitle timestamp")
    return first_visible(((int(hours)*60+int(minutes))*60+int(seconds))*1000+int(ms))


def subtitles(path, report, pins):
    windows = report["captions"]["page_windows"]
    out = {}
    for lang in ("ja", "zh"):
        p = path/("ac7205__"+lang+".srt")
        history.link(pins, p, report["captions"]["sidecars"][p.name])
        parts = p.read_text(encoding="utf-8-sig").strip().split("\n\n")
        for part, win in zip(parts, windows, strict=True):
            page, timing, text = part.split("\n", 2)
            check(int(page) == win["page"] and [frame_of(t) for t in timing.split(" --> ")] ==
                  [win["start"], win["end"]] and text.strip()
                  and win["basis"] == "PARENT_STATIC_KEY", "unbound subtitle")
            k = (win["event"], lang)
            check(k not in out, "duplicate subtitle")
            out[k] = sha(text.encode("utf-8"))
    check(len(out) == 18, "caption coverage")
    return out


def native_body(layers, hosts, event, start, pins, bound):
    """Compare bound asset and Z2D intervals, not assumed encoded frame equality."""
    rows = [x for x in layers if x["event"] == event and int(x["first"]) >= start]
    check(len(rows) == 2, "missing base or loop")
    sources = []
    for x in rows:
        b = bound[x["identity"]]
        check(b["name"] == x["source"] and b["frames"] == x["source_frames"] and
              int(x["end"])-int(x["first"]) == int(b["frames"]), "wrong source span")
        history.link(pins, Path(b["path"]), b["mp4_sha256"])
        sources.append((x["identity"], b["raw_sha256"], b["mp4_sha256"],
                        int(x["first"])-start, int(x["end"])-start))
    nodes = [(h["host"], h["sha256"], int(h["start"])-start, h["flags"], h["frames"], h["loop"])
             for h in hosts if h["event"] == event and int(h["start"]) >= start]
    check(len(nodes) == 2 and sorted(x[2] for x in nodes) == [0, 1], "wrong body or caption key")
    return sorted(sources), sorted(nodes)


def mapping(paths, order, omit):
    """Project the four prefixed chapters to the shared intro and their direct bodies."""
    kept = [e for e in order if e not in omit]
    rank = {e: i for i, e in enumerate(kept)}
    check(len(rank) == len(kept) and set(omit) <= set(order) and INTRO in rank, "order domain")
    result = []
    for r in paths:
        original = r["retained"].split("|")
        projected = [u for e in original for u in ([INTRO, omit[e]] if e in omit else [e])]
        check(all(e in rank for e in projected) and [rank[e] for e in projected] ==
              sorted({rank[e] for e in projected}), "loss or reversal")
        result.append(dict(row=r["row"], original=r["retained"], proposed_visual_units="|".join(projected),
                           deferred_512=r["terminal_deferred"], exact_audio_claim=False))
    return result


def playback(media, pairs):
    checks = []
    for item in media:
        path = Path(item["path"])
        check((item["frame_count"], item["width"], item["height"], item["audio_channels"],
               item["audio_sample_rate"], item["frame_rate"]) == (3827, 416, 232, 2, 48000, "30/1"),
              "unsupported grid")
        y = np.frombuffer(geo.ao.media.decode(path), "u1").reshape(3827, 232, 416)
        pcm = np.frombuffer(geo.ao.media.decode(path, "0:a:0", fmt="audio"), "<i2").reshape(-1, 2)
        check(0 <= len(pcm)-3827*SAMPLES < 1024, "audio span")
        digest = sha(pcm.tobytes())
        for row in pairs:
            a, b, n = row["prefixed_start"]+20, row["direct_start"], row["body_frames"]
            mad = np.abs(y[a:a+n].astype(np.int16)-y[b:b+n]).mean(axis=(1, 2))
            exact_y = int(np.count_nonzero(mad == 0))
            exact_pcm = np.array_equal(pcm[a*SAMPLES:(a+n)*SAMPLES], pcm[b*SAMPLES:(b+n)*SAMPLES])
            checks.append(dict(edition=item["edition"], media_sha256=item["sha256"], decoded_pcm_sha256=digest,
                               request=row["request"], frames=n, luma_mad_mean=round(float(mad.mean()), 6),
                               luma_mad_max=round(float(mad.max()), 6), equal_luma_frames=exact_y,
                               pcm_equal=bool(exact_pcm), worst_offset=int(mad.argmax())))
        del y, pcm
    check(len(checks) == 12 and len({x["decoded_pcm_sha256"] for x in checks}) == 1
          and not any(x["pcm_equal"] for x in checks), "review sound comparison")
    return checks


def audit(root):
    pins = {}
    paths, = geo.readback(root, pins, news.OUT, V365, ["ROUTES.csv"])
    _, _, hosts, layers = geo.ao.sec.tables(root, pins, "EVENTS.csv", "CUTS.csv", "HOSTS.csv", "LAYERS.csv")
    _, bound = geo.pictures(root, pins)
    group, report, mix = geo.prior_edits(root, pins)[1][news.FAMILY]
    check(group["review_group_id"] == "ac7205_exhaustive_native416_v334"
          and {x["edition"] for x in group["media"]} == {"ja", "zh", "none"}, "different review")
    chapters = geo.keyed(mix["chapters"], "event")
    order = [c["event"] for c in mix["chapters"]]
    cues = mix["cues"]
    check(len(cues) == 41 and {q["bus"] for q in cues} == {"SE", "VOICE"}
          and sum(q["bus"] == "VOICE" for q in cues) == 9 and len(mix["excluded"]) == 3
          and all(s["bus"] == "BGM" and s["disposition"] == "EXCLUDE_BGM" and s["request"] == "226"
                  for s in mix["excluded"]), "different audio contract")
    for u in cues:
        history.link(pins, Path(u["source"]), u["sha256"])
        chapter = chapters[u["unit"]]
        check(chapter["start_frame"]*SAMPLES+u["start_sample"] == u["destination_sample"]
              and u["destination_sample"]+u["samples"] <= chapter["end_frame_exclusive"]*SAMPLES,
              "outside chapter")
    captions = subtitles(Path(group["media"][0]["path"]).parent, report, pins)
    pages = geo.keyed(report["captions"]["page_windows"], "event")
    docs = {}
    for k, h in mix["sources"].items():
        p = Path(k)
        if p.parent.name == "events":
            doc = geo.pinned(pins, p, h)
            check(doc["event"] == p.stem and p.stem not in docs, "wrong event input")
            docs[p.stem] = doc
    check(set(docs) == set(order), "missing chapter plan")
    intros = [q for q in cues if q["request"] == "10390"]
    check(len(intros) == 5 and len({(q["sha256"], q["samples"], q["start_sample"]) for q in intros}) == 1
          and {q["samples"] for q in intros} == {122299},
          "inconsistent intro sound")
    intro = clips(docs[INTRO], pins)
    check(len(intro) == 77 and len(set(intro)) == 20 and intro[19:] == [intro[19]]*58, "different intro")
    result, effects = [], []
    for a, b in repeats(cues):
        left, right = a["unit"], b["unit"]
        l, r = chapters[left], chapters[right]
        x, y = clips(docs[left], pins), clips(docs[right], pins)
        check(len(x) == l["end_frame_exclusive"]-l["start_frame"]
              and len(y) == r["end_frame_exclusive"]-r["start_frame"] and x == intro[:20]+y,
              "legacy frame keys differ")
        bodies = [native_body(layers, hosts, e, t, pins, bound) for e, t in ((left, 20), (right, 0))]
        check(bodies[0] == bodies[1], "different native body")
        check((a["start_sample"], b["start_sample"]) == (21*SAMPLES, SAMPLES)
              and a["basis"] == b["basis"] == "parent_frame"
              and a["samples"] == a["granule"] == b["granule"]
              and all(captions[left, lang] == captions[right, lang] for lang in ("ja", "zh")),
              "not a captioned voice repeat")
        for u in (a, b):
            e = u["unit"]
            page = pages[e]
            sub, = docs[e]["subtitles"]
            check(page["requests"] == u["request"] == str(sub["voice_request_id"])
                  and page["start"]*SAMPLES == u["destination_sample"]
                  and sub["event_global_start_resolved"] is True
                  and sub["event_global_start_frame"]*SAMPLES == u["start_sample"]
                  and sha(sub["text"].encode()) == captions[e, "ja"], "unbound caption")
        effects.extend(compare_se(cues, left, right, 20*SAMPLES))
        result.append(dict(prefixed=left, direct=right, request=a["request"], body_frames=len(y),
                           prefixed_start=l["start_frame"], direct_start=r["start_frame"],
                           prefixed_voice_frame=pages[left]["start"], direct_voice_frame=pages[right]["start"],
                           page_length_delta=(pages[left]["end"]-pages[left]["start"])-
                                             (pages[right]["end"]-pages[right]["start"]),
                           voice_samples=a["samples"], voice_sha256=a["sha256"],
                           ja_text_sha256=captions[left, "ja"], zh_text_sha256=captions[left, "zh"],
                           common_sources="|".join(f"{v[0]}:{v[1]}" for v in bodies[0][0]),
                           edit_key_sha256=sha(history.json_bytes(y)), exact_av_alias=False))
    check(len(result) == 4 and sorted(x["after_align_samples"] for x in effects) == [352]+[640]*4
          and {x["unit"] for x in intros} == {INTRO, *(x["prefixed"] for x in result)}, "pair counts")
    omit = {x["prefixed"]: x["direct"] for x in result}
    routes = mapping(paths, order, omit)
    keep = [e for e in order if e not in omit]
    sound_keys = {(q["bus"], q["request"], q["sha256"]) for q in cues}
    check({(q["bus"], q["request"], q["sha256"]) for q in cues if q["unit"] in keep} == sound_keys,
          "unique request would be lost")
    checks = playback(group["media"], result)
    voice = sum(p["voice_samples"] for p in result)
    body = sum(p["body_frames"] for p in result)
    check((voice, body, len(routes), len(keep)) == (841827, 622, 98, 17), "scope drift")
    recordings = {q["sha256"] for q in cues if q["bus"] == "VOICE"}
    check(len(recordings) == 5 and len(sound_keys) == 17, "recording coverage")
    summary = dict(group=group["review_group_id"], status="HOLD_REVIEW_AND_UPLOAD",
                   voices=9, distinct_voice_recordings=len(recordings), repeated_body_frames=body,
                   additional_shared_intro_frames=20*len(result), repeated_voice_samples=voice,
                   repeated_voice_seconds=voice/48000, exact_av_duplicates=0, tested_pairs=len(result),
                   original_frames=3827, projected_frames_only=3827-body-20*len(result),
                   original_chapters=len(order), proposed_visual_units=keep, visual_routes=len(routes),
                   retained_request_identities=len(sound_keys), retained_all_mix_timings=False,
                   approved=False, changed_media=False, requires=[
                       "preserve alternate effect timing in the ledger; no arbitrary cut on the encoded master",
                       "verify border handoff, opening frame, actual loop/hold and caption endpoints",
                       "check continuity and all languages before any human review replacement"])
    return policy.outputs(summary, pins, PAIRS=result, EFFECTS=effects, PLAYBACK=checks, COVERAGE=routes)


if __name__ == "__main__":
    policy.run(audit, OUT, __doc__)
