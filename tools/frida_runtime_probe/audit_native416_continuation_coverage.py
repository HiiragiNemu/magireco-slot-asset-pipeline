"""Look for the P16 text loss in the seven v316 audio revisions in v21."""
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_limiter_release as v21
from . import audit_native416_secondary_audio as secondary
from . import repair_native416_limiter_clock as fx
from . import report_final_media_history as history
from .audit_final_media_history import check
from .audit_native416_review_voice_grid import subtitle_clock
from .audit_native416_shared_endings import pinned
from .build_no_bgm_story_family_editions import is_exact_graphical_continuation

OUT = "native416_continuations_v324_20261213"


def requests(cue):
    key = str(cue.get("voice_request_id", ""))
    if not key:
        check(is_exact_graphical_continuation(cue) and not cue.get("merged_voice_request_ids"),
              "unbound subtitle")
        return []
    merged = [str(r) for r in cue.get("merged_voice_request_ids", [key])]
    check(key in merged and len(set(merged)) == len(merged) and all(merged), "invalid merge")
    return merged


def pair(paths, pins, refs):
    check(set(paths) == {"ja", "zh"}, "both subtitle tracks required")
    for item in paths.values():
        history.link(pins, item, refs[str(item)])
    t = subtitle_clock(paths["ja"])
    check(t and t == subtitle_clock(paths["zh"]), "subtitle edition clocks")
    return Counter(t)


def signal(paths, a, b):
    def gray(path):
        pixels = fx.ff("-ss", str(((round(a*.03)+round(b*.03))//2)/30), "-i", path,
                       "-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-")
        check(len(pixels) == 416*232, "missing representative frame")
        return np.frombuffer(pixels, np.uint8).astype(np.int16)
    baseline = gray(paths["none"])
    values = [int(np.count_nonzero(np.abs(gray(paths[ed])-baseline) > 55)) for ed in ("ja", "zh")]
    check(min(values) >= 100, "no visible burn-in control signal")
    return values


def audit(root):
    pins, rows, summaries = {}, [], []
    hosts, = secondary.tables(root, pins, "HOSTS.csv")
    history.link(pins, fx.PLAN, v21.PLAN)
    plan = fx.read_plan(fx.PLAN)
    release = Path(plan["hub_root"])/"releases"/fx.RELEASE
    check(release.parents[2] == root and release.samefile(release.parents[1]/"CURRENT_REVIEW"), "wrong hub")
    index = pinned(pins, release/"HUMAN_REVIEW_INDEX.json", v21.INDEX)
    for n, group in enumerate(plan["groups"], 1):
        f = group["family"]
        if f not in fx.TARGETS:
            continue
        ref = group["evidence"]
        report = pinned(pins, Path(ref["path"]), ref["sha256"])
        mix = report["mix"]
        paths = {}
        for x in index:
            if x["family"] == f:
                p = Path(x["review_file"])
                check(p.is_relative_to(release) and p.samefile(x["source_file"])
                      and x["evidence_sha256"] == ref["sha256"], "wrong attachment")
                history.link(pins, p, x["sha256"])
                paths[x["edition"]] = p
        check(set(paths) == {"none", "ja", "zh"}, "missing edition")
        sources = mix["sources"]
        base = pair({Path(p).stem.split("__")[-1]: Path(p) for p in sources
                     if p.endswith(".srt") and "exhaustive" in Path(p).name}, pins, sources)
        active = base.copy()
        supplements = {}
        if f == "ac1102":
            entry = report["source_evidence"]
            revision = pinned(pins, Path(entry["path"]), entry["sha256"])
            check(revision["subtitle_source"] == "listening_draft_not_game_text", "ranch exception")
            active = pair({ed: Path(revision["checks"][ed]["srt_path"]) for ed in ("ja", "zh")}, pins, sources)
            supplements = revision["windows"]
            check(set(supplements) == {"4036", "4043", "4044", "4046"}
                  and (base-active).total() == 5 and (active-base).total() == 12, "revision mismatch")
        voices = Counter((x["unit"], str(x["request"])) for x in mix["cues"] if x["bus"] == "VOICE")
        original = Counter()
        covered = Counter()
        for t in mix["chapters"]:
            k = t["event"]
            path, = [Path(p) for p in sources if Path(p).parts[-2:] == ("events", k+".json")]
            d = pinned(pins, path, sources[str(path)])
            for cue in d["subtitles"]:
                ids = requests(cue)
                covered.update((k, req) for req in ids)
                a, b = ij = tuple(round(t["start_frame"]*1000/30)+cue[tick] for tick in ("start_ms", "end_ms"))
                original[ij] += 1
                if not ids:
                    host, = [x for x in hosts if x["event"] == k and x["host"] == cue["z2d_name"]]
                    check(host["status"] == "STRUCTURAL_KEY" and int(host["start"]) == cue["event_global_start_frame"]
                          and active[ij] == 1, "continuation clock")
                    ja, zh = signal(paths, a, b)
                    rows.append(dict(group=n, event=k, host=cue["z2d_name"], start_ms=a, end_ms=b,
                                     ja_signal=ja, zh_signal=zh, source_text=cue["text"]))
        for req, win in supplements.items():
            k = win["event"]
            audio, = [c for c in mix["cues"] if c["unit"] == k and str(c["request"]) == req]
            check(win["source_sha256"] == audio["sha256"] and abs(win["start_sample"]-audio["destination_sample"]) <= 48
                  and any(abs(a-win["start_sample"]/48) <= 1 for a, _ in active), "supplement voice clock")
            covered[k, req] += 1
        check(original == base and covered == voices, "missing clock or voice binding: "+f)
        summaries.append(dict(group=n, family=f, chapters=len(mix["chapters"]), voices=voices.total(),
                              prior_srt=base.total(), current_srt=active.total(), listening_requests=len(supplements),
                              simultaneous_windows=sum(x > 1 for x in active.values())))
    totals = {key: sum(x[key] for x in summaries) for key in
              ("chapters", "voices", "prior_srt", "current_srt", "listening_requests", "simultaneous_windows")}
    check(len(summaries) == 7 and len(rows) == 4 and totals["chapters"] == 98 and totals["voices"] == 175,
          "incomplete target scope")
    status = dict(**totals, families=len(summaries), continuations=len(rows), approval=False,
                  scope="Text clocks, not translation quality. Midpoint pixel deltas are corroboration only.")
    return {"SUMMARY.json": history.json_bytes(status), "INPUTS.json": history.json_bytes(pins),
            "GROUPS.csv": history.csv_bytes(summaries), "CONTINUATIONS.csv": history.csv_bytes(rows)}


if __name__ == "__main__":
    secondary.run_cli(__doc__, OUT, audit)
