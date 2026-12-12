"""Compare v21 caption presence with event-global host keys. Not a runtime visibility claim."""
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_continuation_coverage as cv
from . import repair_ac1101_dual_stream as comparison
from . import report_final_media_history as history
from .audit_final_media_history import check
from .audit_native416_shared_endings import pinned
from .build_independent_scene_release import format_srt_time, parse_srt

sec, fx = cv.secondary, cv.fx
OUT = "native416_caption_exits_v330_20261213"
DISPLAY_NAMES = {"iro": "環いろは", "yac": "七海やちよ", "tur": "由比鶴乃", "mif": "梓みふゆ"}
REVISION = comparison.PLAN


def source_page(cue, offset, remaining, family):
    """Match a page by both endpoints, text and speaker in simultaneous windows."""
    a, b = (offset+cue[k] for k in ("start_ms", "end_ms"))
    if family == "ac1102":
        b = comparison.cap.TRIM_ENDS.get(a, b)
    matches = [(i, sub) for i, sub in remaining.items() if sub["start_ms"] == a and sub["end_ms"] == b
               and cue["text"].replace("\n", "") in sub["text"].replace("\n", "")]
    if len(matches) > 1:
        name = DISPLAY_NAMES.get(cue["speaker_code"])
        matches = [(i, s) for i, s in matches if (s["text"].startswith(name+"：") if name else "：" not in s["text"])]
    # An identical unprefixed line at identical times is a multiset, not one dropped occurrence.
    check(matches and len({s["text"] for _, s in matches}) == 1, f"page mismatch: {a} {b} {cue['z2d_name']}")
    i = matches[0][0]
    del remaining[i]
    return i


def parent(cue, event, hosts, runtime):
    k, name = event["event"], cue["z2d_name"]
    if not name:
        check(k == "ac1103_013" and cue["subtitle_source"] == "official_runtime_capture", "no clock")
        return None, None, "RUNTIME_MS_RETAIN"
    check(cue["event_global_start_resolved"] is True, "child-local only")
    if (k, name) == ("ac1104_017", "cap1104_banana_iro_043"):
        check(runtime["group_name"] == event["family"] and int(runtime["event_code"], 16) == int(event["code"], 16)
              and cue["voice_request_id"] == "2677", "unverified numbered instance")
        cut, = [c for s in runtime["scenes"] for c in s["cuts"] if c["cut_name"] == k]
        node, = [n for n in sec.nodes(cut["nodes"]) if n["name"] == name+".z2d1"]
        motion, = [m for m in node["motions"] if m["is_z2d_motion"]]
        key, = motion["keys"]
        check(node["type"] == 20 and node["time_remap_pointer"] is None and cut["instance_offset_frames"] == 0
              and cut["cut_start_frame"] == 0 and key["floats"] == [302, 318, 302, 331, 302, 318, -1]
              and key["flags"] == [0, 2, 0] and cue["event_global_start_frame"] == 302, "instance clock")
        return 302, 319, "RUNTIME_NUMBERED_HOST"
    h, = [h for h in hosts if h["event"] == k and h["host"] == name]
    check(h["role"] == "primary" and h["status"] == "STRUCTURAL_KEY" and int(h["cut_offset"]) == 0,
          "ambiguous offset")
    a, last = json.loads(h["fields"])[:2]
    check(a == int(h["start"]) == cue["event_global_start_frame"] and a <= last, "key mismatch")
    if runtime:
        check(sec.verify_host(event, h, runtime) == a, "host drift")
    return a, last+1, "PARENT_RUNTIME_KEY" if runtime else "PARENT_STATIC_KEY"


def classify(x, y):
    a, b = max(x["start"], y["start"]), min(x["end"], y["end"])
    if a >= b:
        return None
    if x["first"] is None or y["first"] is None:
        status = "SEPARATE_CLOCK_RETAIN"
        simultaneous = None
    else:
        simultaneous = max(0, min(x["stop"], y["stop"])-max(x["first"], y["first"]))
        status = "KEYS_OVERLAP_RETAIN" if simultaneous else "EDIT_ONLY_OVERLAP_CHECK"
    return dict(family=x["family"], event=x["event"], next_event=y["event"], left=x["page"], right=y["page"],
                start=a, end=b, frames=b-a, parent_intersection=simultaneous, status=status)


def active_srt(pins, report):
    mix = report["mix"]
    sources = mix["sources"]
    paths = {Path(s).stem.split("__")[-1]: Path(s) for s in sources
             if s.endswith(".srt") and "exhaustive" in Path(s).name}
    supplements = {}
    if report["family"] == "ac1102":
        ref = report["source_evidence"]
        rev = pinned(pins, Path(ref["path"]), ref["sha256"])
        check(rev["subtitle_source"] == "listening_draft_not_game_text", "ranch scope")
        paths = {lang: Path(rev["checks"][lang]["srt_path"]) for lang in ("ja", "zh")}
        supplements = rev["windows"]
    cv.pair(paths, pins, sources)
    return {lang: parse_srt(p) for lang, p in paths.items()}, supplements


def pages(group, pins, events, hosts, captures, number):
    f, ref = group["family"], group["evidence"]
    report = pinned(pins, Path(ref["path"]), ref["sha256"])
    fx.validate(group, report)
    for item in group["media"]:
        history.link(pins, Path(item["path"]), item["sha256"])
    mix = report["mix"]
    active, supplements = active_srt(pins, report)
    remaining = dict(enumerate(active["ja"], 1))
    frames = group["media"][0]["frame_count"]
    rows = {}
    voices = Counter((x["unit"], x["request"]) for x in mix["cues"] if x["bus"] == "VOICE")
    expected = Counter()

    def record(i, k, name, ids, first, stop, basis):
        sub = active["ja"][i-1]
        a, b = (comparison.first_visible(sub[field]) for field in ("start_ms", "end_ms"))
        check(0 <= a < b <= frames and i not in rows, "page reused or outside edit")
        rows[i] = dict(group=number, family=f, event=k, page=i, host=name, requests="|".join(ids),
                       basis=basis, start=a, end=b, first=first, stop=stop,
                       start_delta=None if first is None else a-first,
                       end_delta=None if stop is None else b-stop)

    for t in mix["chapters"]:
        k, start = t["event"], t["start_frame"]
        path, = [Path(p) for p in mix["sources"] if Path(p).parts[-2:] == ("events", k+".json")]
        doc = pinned(pins, path, mix["sources"][str(path)])
        check(doc["event"] == k and events[k]["family"] == f, "source drift")
        for cue in doc["subtitles"]:
            ids = cv.requests(cue)
            i = source_page(cue, round(start*1000/30), remaining, f)
            expected.update((k, req) for req in ids)
            a, b, basis = parent(cue, events[k], hosts, captures.get(k))
            if a is not None:
                a, b = start+a, start+b
                check(start <= a < b <= t["end_frame_exclusive"], "outside chapter")
            record(i, k, cue["z2d_name"], ids, a, b, basis)
    for i, s in remaining.items():
        req, = [r for r, w in supplements.items() if w["start_sample"]/48-1 <= s["start_ms"] < w["end_ms"]]
        w = supplements[req]
        expected[w["event"], req] = 1
        record(i, w["event"], w["host"], [req], None, None, "LISTENING_DRAFT_RETAIN")
    check(expected == voices and len(rows) == len(active["zh"]), "coverage mismatch")
    return [rows[i] for i in sorted(rows)], active


def draft(group, active, conflicts):
    """Only suggest edits for verified non-concurrent keys. Never trim the audio."""
    f, = {x["family"] for x in group}
    clocks = {"PARENT_RUNTIME_KEY", "RUNTIME_NUMBERED_HOST"}
    replacements = {}
    for pair in conflicts:
        if pair["status"] != "EDIT_ONLY_OVERLAP_CHECK":
            continue
        x, y = group[pair["left"]-1], group[pair["right"]-1]
        check(x["basis"] in clocks and y["basis"] in clocks and x["event"] == y["event"]
              and x["first"] < x["stop"] <= y["first"] and x["start"] < x["stop"] < x["end"],
              "unsafe draft")
        replacements[x["page"]] = x["stop"]
    result = {}
    for lang, original in active.items():
        blocks = []
        for i, sub in enumerate(original, 1):
            b = sub["end_ms"] if i not in replacements else replacements[i]*1000//30
            check(b > sub["start_ms"] and (i not in replacements or
                  comparison.first_visible(b) == replacements[i]), "invalid proposal")
            blocks.append(f"{i}\n{format_srt_time(sub['start_ms'])} --> {format_srt_time(b)}\n{sub['text']}")
        result[f"{f}_key_exit_comparison__{lang}.srt"] = ("\n\n".join(blocks)+"\n").encode()
    revised = [dict(x, end=replacements.get(x["page"], x["end"])) for x in group]
    remaining = [d for x, y in combinations(revised, 2) if (d := classify(x, y))]
    check([(x["left"], x["right"], x["status"]) for x in remaining] ==
          [(x["left"], x["right"], x["status"]) for x in conflicts if x["status"] != "EDIT_ONLY_OVERLAP_CHECK"],
          "genuine overlap lost")
    return replacements, result


def check_drafts(root, g, pins, active, changes, drafts):
    """Render text in memory over the exact NONE file. No encoded media or active sidecars."""
    f = g["family"]
    video, = [m for m in g["media"] if m["edition"] == "none"]
    none = Path(video["path"])
    if f == "ac1101":
        none = comparison.path_at(root/comparison.OUT, "none")
        history.link(pins, none, "3E5712F76930C124F417998055CFD2994AAC06D10EC5EF1B6A0935D203DAD43F")
    sources = pinned(pins, Path(g["evidence"]["path"]), g["evidence"]["sha256"])["mix"]["sources"]
    p, = [Path(x) for x in sources if x.endswith("family_editions_manifest.json")]
    items = pinned(pins, p, sources[str(p)])["source_snapshots"]
    font, = [x for x in items if x["label"] == "audited subtitle font"]
    profile, = [x for x in items if "layout 416x232" in x["label"]]
    history.link(pins, Path(font["path"]), font["sha256"])
    style = pinned(pins, comparison.cap.TOOL/"subtitle_layout_profiles"/Path(profile["path"]).name,
                   profile["sha256"])
    font_dir = Path(font["path"]).parent.as_posix().replace(":", "\\:")
    frames = video["frame_count"]
    result = []
    with TemporaryDirectory() as scratch:
        def decode(filt):
            # Evaluate frame n at floor(1000*n/30) milliseconds. The 1/30000
            # tick is < 1/3 ms and avoids floating truncation to the previous ms
            # on exact seconds. Never preserve this tick in an output stream.
            graph = ("settb=1/30000,setpts=N*1000+1,"+filt+
                     ",settb=1/30,setpts=N,extractplanes=y,crop=416:78:0:154")
            raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", none,
                "-an", "-vf", graph, "-fps_mode", "passthrough",
                "-pix_fmt", "gray", "-f", "rawvideo", "-"], cwd=scratch)
            return np.frombuffer(raw, np.uint8).reshape(frames, 78, 416)

        reference = decode("null")
        for lang in ("ja", "zh"):
            name = f"{f}_key_exit_comparison__{lang}.srt"
            path = Path(scratch)/name
            path.write_bytes(drafts[name])
            edited = parse_srt(path)
            flags = np.zeros(frames, bool)
            for i, (before, after) in enumerate(zip(active[lang], edited, strict=True), 1):
                expected = dict(before)
                if i in changes:
                    expected["end_ms"] = changes[i]*1000//30
                check(expected == after, "sidecar round-trip")
                a, b = (comparison.first_visible(after[k]) for k in ("start_ms", "end_ms"))
                flags[a:b] = True
            sample = decode(comparison.cap.subtitle_filter(style, srt_path=name, fonts_dir=font_dir))
            counts = np.concatenate([(abs(sample[j:j+60].astype(np.int16)-reference[j:j+60]) > 55).sum((1, 2))
                                     for j in range(0, frames, 60)])
            missing = np.flatnonzero(flags & (counts < 45))
            stray = np.flatnonzero(~flags & (counts >= 10))
            check(not len(missing) and not len(stray), f"{f}/{lang}: absent {missing[:6]} stray {stray[:6]}")
            result.append(dict(family=f, lang=lang, base=str(none), frames=frames,
                expected_on=int(flags.sum()), minimum_signal=int(counts[flags].min()),
                max_off=int(counts[~flags].max()), subtitle_pages=len(edited), adjusted=len(changes)))
    return result


def audit(root):
    pins = {}
    history.link(pins, fx.PLAN, REVISION)
    plan = fx.read_plan(fx.PLAN)
    events, hosts = sec.tables(root, pins, "EVENTS.csv", "HOSTS.csv")
    event_map = {x["event"]: x for x in events}
    rows, edges, by_family, output, changes, tests = [], [], {}, {}, {}, []
    for number, g in enumerate(plan["groups"], 1):
        f = g["family"]
        if f not in fx.TARGETS:
            continue
        captures = {}
        if f in sec.CAPTURES:
            rel, digest = sec.CAPTURES[f]
            captures = pinned(pins, root/rel, digest)["events"]
        group, active = pages(g, pins, event_map, hosts, captures, number)
        pairs = [d for x, y in combinations(group, 2) if (d := classify(x, y))]
        rows.extend(group)
        edges.extend(pairs)
        by_family[f] = dict(pages=len(group), overlaps=dict(Counter(d["status"] for d in pairs)))
        if any(d["status"] == "EDIT_ONLY_OVERLAP_CHECK" for d in pairs):
            changes[f], drafts = draft(group, active, pairs)
            tests.extend(check_drafts(root, g, pins, active, changes[f], drafts))
            output.update(drafts)
    check(len(rows) == 181 and len(by_family) == 7 and sum(x["first"] is not None for x in rows) == 170
          and {f: len(v) for f, v in changes.items()} == {"ac1101": 4, "ac1103": 2, "ac1104": 13}
          and set(x["start_delta"] for x in rows) == {None, 0, 1},
          "caption scope drift")
    summary = dict(families=by_family, bilingual_pages=len(rows), clocks=dict(Counter(x["basis"] for x in rows)),
                   pairs=dict(Counter(x["status"] for x in edges)), proposed_ends=changes,
                   first_frame_delta=dict(Counter(x["start_delta"] for x in rows if x["first"] is not None)),
                   checks=sum(x["frames"] for x in tests), aliases_or_speakers_changed=False,
                   media_changed=False, approved=False,
                   scope="Ideal 30 fps edit vs parent key intervals, not legacy VFR burns or on-device visibility. "
                         "Private SRT drafts, not for adding over burned-in editions.")
    return {**output, "SUMMARY.json": history.json_bytes(summary), "PAGES.csv": history.csv_bytes(rows),
            "ON_OFF.csv": history.csv_bytes(tests),
            "INTERSECTIONS.csv": history.csv_bytes(edges), "INPUTS.json": history.json_bytes(pins)}


if __name__ == "__main__":
    sec.run_cli(__doc__, OUT, audit)
