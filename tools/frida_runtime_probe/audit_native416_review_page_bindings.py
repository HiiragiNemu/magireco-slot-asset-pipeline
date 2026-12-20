"""Join the other fifteen first-watch longforms to bilingual pages and editorial playback stems."""
import argparse
from collections import Counter
from pathlib import Path

from . import audit_native416_review_voice_dwell as dwell
from .audit_final_media_history import check, sha

geo, fam, stages, fifo = dwell.geo, dwell.fam, dwell.stages, dwell.fifo
OUT = "native416_review_page_bindings_v547_20261216"
GROUPS = (*range(7, 16), *range(36, 42))
V441 = ("native416_guide_coverage_v441_20261214",
        "A05B1B1CAC83AC95CEDA2A555974369552C62DACC0C5AA4430A642AE46958E2C")
V442 = ("native416_guide_edit_v442_20261214",
        "FD4747DED82C3FE1CF3F0ADC16A98140F724D203A8C619AB9C093C956F16D39C")
V448 = ("ac5001_flying_edit_v448_20261215",
        "F2874FDBB0262FF2DB036D7AA92FB7872B5702B3FEF2B56C996EC10C44CCAF9B")


def previous(pins, doc):
    ref = doc["source_evidence"]
    old = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    check(old["family"] == doc["family"], "family changed")
    return old


def guide(root, pins, doc):
    check(doc["edit_digest"] == V442[1] and root/V442[0] == Path(doc["edit_directory"])
          and doc["caption_revision"] == "sqb_speaker_r3", "different guide")
    calls, pages = geo.readback(root, pins, *V442, ["MIX.csv", "CUES.csv"])
    action, wheel = geo.readback(root, pins, *V441, ["ACTION_AUDIO.csv", "AUDIO.csv"])
    for z in calls:
        if z["bus"] != "VOICE":
            continue
        src, = [s for s in action+wheel if s["event"] == z["event"] and s["request"] == z["request"]
                and s["start_sample"] == z["local"] and s["bus"] == "VOICE" and s["action"] == "INCLUDE"]
        check(src["sha256"] == z["sha256"] and int(src["samples"]) == int(z["stop"])-int(z["sample"])
              and z["clock"] == "parent_frame", "unbound guide entry")
        z["host"] = src["host"]
    return calls, [dict(t, ja="小さいキュゥべえ："+t["ja"]) for t in pages]


def materialize(root, pins, k, doc):
    """Normalize manifests only. Group 38 contributes the voiced 331-frame intro, not its later SE bed."""
    if k in (7, 8):
        old = previous(pins, doc)
        if k == 8:
            check(old["captions"] == doc["captions"], "different 08 pages")
            old = previous(pins, old)
        mix = old["mix"]
        return mix["cues"], doc["captions"]["page_windows"], mix["chapters"], mix
    ch = doc["chapters"]
    if 9 <= k <= 15:
        return doc["tracks"], doc["pages"], ch, dict(gain=doc["gain"], pcm_sha256=doc["pcm"])
    if k == 38:
        info, calls = geo.readback(root, pins, *V448, ["SUMMARY.json", "SOUND.csv"])
        check(ch[0]["start_frame"] == 0 and ch[0]["end_frame_exclusive"] == info["sound"]["frames"] == 331
              and doc["mix"]["uses"]["2833"] == 1 and doc["mix"]["intro_gain"] == info["sound"]["gain"]
              and len(calls) == 2 and all(s["occurrences"] == "36" for s in calls), "intro scope")
        # One shared call, not 36 calls and not an observed selection of variant 001.
        event = "ac5001_001"
        voice, = [s for s in calls if s["bus"] == "VOICE"]
        check(voice["request"] == "2833" and voice["start"] == "52800", "draw intro")
        sub = dict(event=event, request="2833", start_frame=33, end_frame_exclusive=66)
        for lang in dwell.LANG:
            page, = doc["cues"][lang]
            check((page["start_ms"], page["end_ms"]) == (1100, 2200), "intro text clock")
            sub[lang] = page["text"]
        return ([dict(s, event=event, sample=s["start"]) for s in calls], [sub],
                [dict(ch[0], event=event)], info["sound"])
    if k == 41:
        calls, pages = guide(root, pins, doc)
        return calls, pages, ch, doc["edit"]
    calls = doc["audio_events"]
    if k == 37:
        ref = doc["source_evidence"]
        inputs, = geo.readback(root, pins, Path(ref["path"]).parent, ref["sha256"], ["INPUTS.json"])
        for t in calls:
            prefix = f'snd_{int(t["sound_id"]):05d}_'
            (t["path"], t["sha256"]), = [(p, h) for p, h in inputs.items()
                                         if Path(p).name.startswith(prefix) and p.endswith(".ogg")]
    return calls, doc["captions"]["pages"], ch, doc["mix"]


def position(k, record):
    if k in (7, 8, 37):
        pos, n = record["destination_sample"], record.get("used", record["samples"])
    elif k == 36:
        pos, n = int(record["global_frame"])*1600, int(record["samples_used"])
    elif k == 41:
        pos, n = int(record["sample"]), int(record["stop"])-int(record["sample"])
    else:
        pos = int(record["sample"])
        n = int(record["samples_48000"] if k == 40 else record["samples"])
    check(pos >= 0 and n > 0 and int(record.get("end_sample", pos+n)) == pos+n, "stem span")
    return pos, n


def chapter(chapters, event, pos):
    row, = [t for t in chapters if (t["event"] == event or t.get("result") == event)
            and t["start_frame"]*1600 <= pos < t["end_frame_exclusive"]*1600]
    start = row["start_frame"] if row["event"] == event else row["transition"]
    check(start*1600 <= pos, "before transition")
    return start, row["end_frame_exclusive"]


def voices_for(k, tracks, chapters, sites, direct):
    placement, stems = {}, []
    for i, t in enumerate(tracks, 1):
        e, q = t.get("unit", t.get("event")), str(t["request"])
        h, bus = t["sha256"], t["bus"]
        pos, n = position(k, t)
        check(bus in ("SE", "VOICE") and pos+n <= chapters[-1]["end_frame_exclusive"]*1600,
              "unknown bus or outside mix")
        stem = dict(group=k, ordinal=i, event=e, request=q, bus=bus, sample=pos, samples=n,
                    sha256=h, path=t.get("path", t.get("source", "")), pcm_sha256=t.get("pcm_sha256", ""),
                    gain_proof=k != 38 or e == "ac5001_001")
        stems.append(stem)
        if bus != "VOICE":
            continue
        base, limit = chapter(chapters, e, pos)
        check((e, q) not in placement and pos % 1600 == 0 and pos+n <= limit*1600,
              "ambiguous occurrence or crossed chapter")
        s, = [z for z in sites if z["event"] == e and z["request"] == q]
        check(t.get("host", s["host"]) == s["host"] and s["calls"] == "1"
              and s["timing_permission"] == "False", "site identity")
        local = pos//1600-base
        if k == 39:
            check((s["source"], s["clock"], s["status"]) == ("V427", "EDIT_GLOBAL", "BOUND_PAGE")
                  and int(s["first"])*1600 == pos and t["local_frame"] == local
                  and t["host_sha256"] == s["sha256"], "ac7108/ac7109 edit clock")
        else:
            src = direct["sources"][q]
            call, = [c for c in direct["callbacks"] if c["event"] == e and c["request"] == q
                     and c["host"] == s["host"]]
            check((s["source"], s["clock"], s["status"]) == ("V320", "EVENT_LOCAL", "STRUCTURAL_KEY")
                  and src["sha256"] == h and src["bus"] == call["bus"] == "VOICE"
                  and call["predicted_frame"] == int(s["first"]) == local
                  and src["samples"] == int(t.get("samples", n)) and src["samples"] >= n,
                  "parent, source or sample mismatch")
        placement[e, q] = dict(group=k, event=e, request=q, ordinal=i, host=s["host"],
                               parent_sha256=s["sha256"], site_source=s["source"], sha256=h,
                               chapter_first=base, chapter_end=limit, sample=pos, samples=n,
                               role="shared_draw_intro" if k == 38 else "editorial_placement")
    return list(placement.values()), stems


def assign(lines, event, request, first):
    """A host with no call may be covered by exactly one already running take, never a new sound."""
    if request:
        matches = [z for z in lines if z["event"] == event and z["request"] == request]
    else:
        matches = [z for z in lines if z["event"] == event and z["sample"] < first*1600
                   < z["sample"]+z["samples"]]
    check(len(matches) == 1, "ambiguous or missing page owner")
    return matches[0]

def bind_pages(k, doc, windows, lines, source, sites, pins):
    tracks = {l: [s for s in source if int(s["group"]) == k and s["edition"] == l] for l in dwell.LANG}
    sidecars = doc.get("sidecars", doc.get("captions", {}).get("sidecars"))
    for lang, track in tracks.items():
        p, = {Path(z["source_path"]) for z in track}
        cues = dwell.burns.pg.load_srt(p, sidecars[p.name], pins)
        for i, (z, c) in enumerate(zip(track, cues, strict=True), 1):
            check(z["source_sha256"] == sidecars[p.name] and z["legacy"] == "False" and
                  z["source_page"] == z["page"] == str(i) and int(z["shift"]) == 0 and
                  (int(z["start_ms"]), int(z["end_ms"]), z["text"]) == (c["start_ms"], c["end_ms"], c["text"])
                  and (int(z["first"]), int(z["end"])) ==
                  (dwell.prior.first(c["start_ms"]), dwell.prior.first(c["end_ms"])), "SRT binding")
    counts, records = Counter(), []
    for z, ja, zh in zip(windows, tracks["ja"], tracks["zh"], strict=True):
        e, q = z["event"], str(z.get("request", z.get("requests")))
        a, b = int(z.get("start_frame", z.get("start"))), int(z.get("end_frame_exclusive", z.get("end")))
        check(ja["first"] == zh["first"] == str(a) and ja["end"] == zh["end"] == str(b)
              and ja["page"] == zh["page"] and ja["text"] == z.get("ja", ja["text"])
              and zh["text"] == z.get("zh", zh["text"]), "declared page mismatch")
        voice = assign(lines, e, q, a)
        order = voice["ordinal"]
        first = not counts[order]
        counts[order] += 1
        check(voice["chapter_first"] <= a < b <= voice["chapter_end"] and
              z.get("recording_sha256", voice["sha256"]) == voice["sha256"], "wrong page source")
        if first:
            check(bool(q) and z.get("host", voice["host"]) == voice["host"] and
                  z.get("triggers", True) and int(z.get("voice_frame", a))*1600 == voice["sample"],
                  "unbound first page")
        else:
            check(records[-1]["ordinal"] == order and records[-1]["end"] <= a and
                  z.get("triggers", False) is False, "non-contiguous lineage")
        if 9 <= k <= 15 or k == 40:
            host, = [s for s in sites if s["event"] == e and s["host"] == z["host"]]
            check(int(host["first"])+voice["chapter_first"] == a and
                  host["sha256"] == z.get("parent_sha256", z.get("host_sha256")) and
                  host["request"] == (q if first else "") and int(host["calls"]) == int(first),
                  "wrong continuation key")
        records.append(dict(group=k, page=int(ja["page"]), event=e, request=voice["request"],
                            ordinal=order, part=counts[order], first=a, end=b, host=z.get("host", voice["host"]),
                            empty_request=not q, listening_draft=z.get("listening_draft", False),
                            ja_sha256=sha(ja["text"].encode()), zh_sha256=sha(zh["text"].encode())))
    check(len(counts) == len(lines), "missing voice captions")
    return records


def build(root):
    pins = {}
    index, watch = geo.readback(root, pins, fifo.locks.WATCH, fifo.locks.V483,
                                ["GROUPS_BY_EDITION.csv", "FIRST_WATCH.csv"])
    source, = geo.readback(root, pins, dwell.burns.pg.OUT, dwell.burns.V480, ["PAGES.csv"])
    sites, = geo.readback(root, pins, *dwell.prior.ORIGIN, ["SITES.csv"])
    direct, = geo.readback(root, pins, "native416_direct_callbacks_v288_20261212", dwell.V288, ["DIRECT.json"])
    active = {int(z["group"]) for z in index if z["status"] == "FIRST_WATCH" and z["edition"] in dwell.LANG}
    check(active == set(GROUPS) | {4, 22}, "inventory changed")
    groups, voices, stems, pages, files = [], [], [], [], []
    for k in GROUPS:
        ref, = [s for s in watch if int(s["group"]) == k]
        doc = geo.pinned(pins, Path(ref["evidence_path"]), ref["evidence_sha256"])
        check(doc["family"] == ref["family"] and ref["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and doc.get("strict_no_bgm", doc.get("audio_profile") == "no_bgm") and
              doc["human_approved"] is False and doc["publishable"] is False, "scope changed")
        tracks, sub, chapters, mix = materialize(root, pins, k, doc)
        lines, roster = voices_for(k, tracks, chapters, sites, direct)
        bound = bind_pages(k, doc, sub, lines, source, sites, pins)
        n = int(ref["frame_count"])
        group_files = []
        for m in doc["media"]:
            lang = m["edition"]
            row, = [z for z in index if int(z["group"]) == k and z["edition"] == lang]
            check(row["status"] == "FIRST_WATCH" and m["sha256"] == row["sha256"] and
                  int(row["frames"]) == m["frame_count"] == n and Path(row["path"]).samefile(m["path"])
                  and row["upload"] == row["approved"] == "False", "unknown version")
            group_files.append(dict(group=k, edition=lang, path=m["path"], sha256=m["sha256"],
                                    frames=n, aac=doc["checks"][lang]["aac"]))
        check(Counter(z["edition"] for z in group_files) == {"none": 1, "ja": 1, "zh": 1}
              and len({z["aac"] for z in group_files}) == 1, "not a triple")
        files.extend(group_files)
        groups.append(dict(group=k, family=doc["family"], frames=n, covered_frames=chapters[-1]["end_frame_exclusive"],
                           voices=len(lines), stems=len(roster), pages=len(bound), gain=mix["gain"],
                           pcm_sha256=mix["pcm_sha256"], evidence=ref["evidence_sha256"]))
        voices.extend(lines)
        stems.extend(roster)
        pages.extend(bound)
    check((len(voices), len(stems), len(pages)) == (183, 400, 244) and
          sum(z["empty_request"] for z in pages) == 11, "coverage")
    summary = dict(groups=15, files=len(files), voice_placements=len(voices), effects=len(stems)-len(voices),
                   distinct_recordings=len({z["sha256"] for z in voices}), bilingual_pages=len(pages),
                   continuation_pages=len(pages)-len(voices), empty_request_pages=11,
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Editorial cue lineage against the existing scripts and manifests, not actual playback. "
                         "The drawn intro is shared; no individual selector is implied. Group 38 later SE excluded.")
    return stages.policy.outputs(summary, pins, GROUPS=groups, FILES=files, STEMS=stems, VOICES=voices, PAGES=pages)


def run(root, mode):
    docs = build(root)
    fam.cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
