"""Audit clock-safe speech chapter joins on the original sample grid. No media writes."""
import argparse
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac0917_longform_prefixes as previous
from . import audit_native416_picture_pts as pts
from . import build_ac0917_exhaustive_authoritative_longform as old
from . import rebuild_native416_sample_clock as clock
from .audit_final_media_history import check, sha
from .repair_ac1101_dual_stream import first_visible

geo, history, SPF = previous.geo, previous.history, clock.SPF
V367 = "284576ED5CA523BD77E1F678D348A74A8D2F55D9FD0F33C63D9C567D548B8C7A"
OUT = "native416_ac0917_splice_audit_v368_20261213"


def recut(chapters, coverage):
    clock.grid(chapters, 2734)
    check(len(chapters) == len({c["event"] for c in chapters}) == 12
          and set(previous.PAIRS) <= {c["event"] for c in chapters}, "duplicate or missing source chapter")
    new, cursor = {}, 0
    for i, ch in enumerate(chapters, 1):
        e, a, b = ch["event"], ch["start_frame"], ch["end_frame_exclusive"]
        if e in previous.PAIRS:
            continue
        new[e] = dict(event=e, chapter=i, old_start=a, old_end=b,
                      start_frame=cursor, end_frame_exclusive=cursor+b-a)
        cursor += b-a
    check(len(new) == 10 and cursor == 2237, "chapter loss")
    clock.grid(list(new.values()), cursor)
    for row in coverage:
        source = row["source"].split("|")
        proposed = [previous.PAIRS.get(e, e) for e in source]
        check(row["proposed"].split("|") == proposed == [e for e in new if e in proposed],
              "missing or out-of-order branch")
    return new


def cat(clip, cuts):
    return np.concatenate([clip[c["old_start"]*SPF:c["old_end"]*SPF] for c in cuts.values()])


def audio_plan(sound, parts, binary, event_file, cuts, excluded):
    plan = dict(binary=binary, families={"ac0917": {"events": event_file}})
    pcm, log = clock.mix(plan, "ac0917", sound, {}, 2734)
    check(log == sound["mix"], "failed to replay 25 clips on original sample grid")
    check({(x["event"], x["request_id"], x["sound_id"]) for x in excluded} ==
          {("ac0917_007", 226, 551), ("ac0917_008", 227, 552), ("ac0917_009", 228, 553)}
          and len(excluded) == 3, "music scope")
    _, buses = clock.read_sound_divide_values(Path(binary["path"]), {x["sound_id"] for x in excluded})
    check(all(clock.VOLUME_BUS[buses[x["sound_id"]]] == x["volume_bus"] == "BGM"
              for x in excluded), "excluded non-music")
    master = cat(pcm, cuts)
    moved = []
    for c in cuts.values():
        e = c["event"]
        for x in log["cues"]:
            if x["chapter"] != c["chapter"]:
                continue
            a = x["destination_sample"]+(c["start_frame"]-c["old_start"])*SPF
            b = a+x["samples"]
            src = Path(x["source"]["path"])
            check(c["start_frame"]*SPF <= a < b <= c["end_frame_exclusive"]*SPF
                  and len(clock.audio(src)) == x["samples"], "truncated cue")
            moved.append(dict(event=e, request=x["request_id"], sound=x["sound_id"], bus=x["bus"],
                              start=a, end=b, slack=c["end_frame_exclusive"]*SPF-b,
                              source_sha256=x["source"]["sha256"]))
        check(sum(x["event"] == e for x in moved) == len(parts[e]["retained_audio"]), "cue count")
    check(Counter(x["bus"] for x in moved) == {"VOICE": 10, "SE": 11}
          and {q["source_sha256"] for q in moved} == {x["source"]["sha256"] for x in log["cues"]},
          "lost unique source")
    return pcm, master, moved


def cs_for_frame(frame):
    # Floor in centiseconds, not nearest: frame must be the first visible one.
    check(isinstance(frame, int) and frame >= 0, "invalid frame")
    cs = frame*100//30
    check(first_visible(cs*10) == frame, "centisecond drift")
    return cs


def old_windows(folder, parts, lang):
    authored = old.global_subtitle_cues(list(parts), parts, lang)
    lines = (folder/("ac0917_exhaustive_"+lang+".ass")).read_text(encoding="utf-8-sig").splitlines()
    windows = []
    for row, line in zip(authored, [x for x in lines if x.startswith("Dialogue: ")], strict=True):
        fields = line.split(",", 9)
        start, end = row["start_ms"], row["end_ms"]
        check(fields[1:3] == [old._ass_time(t) for t in (start, end)]
              and fields[-1] == old._ass_text(row["text"]), "subtitle script drift")
        windows.append(tuple(first_visible(10*round(t/10)) for t in (start, end)))
    return windows


def project_ass(source, pages):
    lines = source.read_text(encoding="utf-8-sig").splitlines()
    result = [s for s in lines if not s.startswith("Dialogue: ")]
    for line, row in zip([s for s in lines if s.startswith("Dialogue: ")], pages, strict=True):
        if row["retained"]:
            fields = line.split(",", 9)
            fields[1:3] = [old._ass_time(10*row[k]) for k in ("start_cs", "end_cs")]
            result.append(",".join(fields))
    return ("\n".join(result)+"\n").encode("utf-8-sig")


def text_control(path, mode, frames):
    # Same renderer, black input, no game footage or device. Both paths are returned to 30 fps.
    vf = {"legacy": "settb=1/15360,setpts=N*512", "grid": "settb=1/30000,setpts=N*1000+1"}[mode]
    check(path.name in ("ac0917_exhaustive_ja.ass", "ac0917_exhaustive_zh.ass"), "untrusted subtitle name")
    raw = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "lavfi", "-i", "color=black:s=416x232:r=30",
        "-vf", vf+",ass=filename="+path.name+",settb=1/30,setpts=N,extractplanes=y,crop=416:102:0:130",
        "-frames:v", str(frames), "-fps_mode", "passthrough", "-f", "rawvideo", "-"], cwd=path.parent)
    return np.frombuffer(raw, "u1").reshape(frames, 102, 416) >= 70


def page_masks(mask, windows):
    previous_end = 0
    for a, b in windows:
        check(previous_end <= a < b <= len(mask), "page span")
        check(not a or a != previous_end or not np.array_equal(mask[a-1], mask[a]), "invisible page change")
        check(not mask[previous_end:a].any() and mask[a].any()
              and (mask[a:b] == mask[a]).all(), "text mask changed")
        previous_end = b
    check(not mask[previous_end:].any(), "caption after final page")


def replay_scripts(root, folder, pages):
    scripts, comparison = {}, []
    old_grid = [(p["old_start"], p["old_end"]) for p in pages]
    new_grid = [(p["new_start"], p["new_end"]) for p in pages if p["retained"]]
    with TemporaryDirectory(dir=root, prefix="ac0917_textcheck_") as scratch:
        for lang in ("ja", "zh"):
            src = folder/("ac0917_exhaustive_"+lang+".ass")
            original = text_control(src, "legacy", 2734)
            shifted = text_control(src, "grid", 2734)
            page_masks(shifted, old_grid)
            difference = np.flatnonzero((original != shifted).any((1, 2))).tolist()
            check(difference == [1551] and not original[1551].any(), "unexpected legacy clock effect")
            observed = [(start+int(start in difference), end) for start, end in old_grid]
            page_masks(original, observed)
            comparison.append(observed)
            name = src.name
            target = Path(scratch)/name
            scripts[name] = project_ass(src, pages)
            target.write_bytes(scripts[name])
            proposed = text_control(target, "grid", 2237)
            page_masks(proposed, new_grid)
            for p in pages:
                if p["retained"]:
                    check(np.array_equal(shifted[p["old_start"]], proposed[p["new_start"]]), "changed text")
            del original, shifted, proposed
    check(comparison[0] == comparison[1], "edition clocks differ")
    for p, (a, b) in zip(pages, comparison[0], strict=True):
        p.update(observed_start=a, observed_end=b, observed_start_error=a-p["expected_old_start"],
                 observed_end_error=b-p["expected_old_end"])
    return scripts


def page_bounds(part, j, cue_start, cue_end):
    sub = part["subtitles"][j]
    start = sub["start_frame"]
    check(sub["timing_evidence"] in clock.EXACT_TIMING and cue_start//SPF <= start
          and (sub["page_index"] != 1 or start*SPF == cue_start), "unbound dialogue start")
    if sub["voice_request_id"] == 8209:
        check(part["event"] == "ac0917_010" and sub["z2d_name"] == "ac8002_chance_btn_mokyu"
              and all(l["parent_z2d"] == sub["z2d_name"] for l in part["layers"]), "wrong button")
        host_end = max(l["event_end_frame_inclusive"] for l in part["layers"])+1
    else:
        host, = [n for n in part["non_movie_text_z2d_nodes"] if n["node"] == sub["z2d_name"]]
        check(start == host["event_global_start_frame"], "wrong page start")
        host_end = host["event_global_end_frame_inclusive"]+1
    if sub["page_index"] < sub["page_count"]:
        following = part["subtitles"][j+1]
        check(sub["subtitle_end_policy"] == "until_exact_next_graphical_page_start"
              and following["voice_request_id"] == sub["voice_request_id"]
              and following["page_index"] == sub["page_index"]+1, "missing next page")
        end = following["start_frame"]
    else:
        check(sub["subtitle_end_policy"] == "max_official_voice_end_and_exact_final_page_host_end",
              "unknown caption end")
        end = max(host_end, (cue_end+SPF-1)//SPF)
    check(0 <= start < end <= part["presentation_frames"], "caption exceeds edit")
    return start, end


def caption_plan(folder, parts, chapters, cuts, log):
    old_ja, old_zh = (old_windows(folder, parts, lang) for lang in ("ja", "zh"))
    check(old_ja == old_zh and len(old_zh) == 18, "language clocks disagree")
    pages, next_start = [], 0
    for i, c in enumerate(chapters, 1):
        e, a = c["event"], c["start_frame"]
        for j, s in enumerate(parts[e]["subtitles"]):
            q, = [x for x in log if x["chapter"] == i and x["request_id"] == s["voice_request_id"]
                  and x["bus"] == "VOICE" and x["sound_id"] == s["voice_sound_id"]]
            voice = q["destination_sample"]-a*SPF
            start, end = page_bounds(parts[e], j, voice, voice+q["samples"])
            x, y = old_zh[len(pages)]
            row = dict(event=e, page=s["page_index"], request=q["request_id"], old_start=x, old_end=y,
                       expected_old_start=a+start, expected_old_end=a+end,
                       start_error=x-a-start, end_error=y-a-end, retained=e in cuts,
                       new_start="", new_end="", start_cs="", end_cs="",
                       zh_sha256=sha(s["zh"].encode()), ja_sha256=sha(s["ja"].encode()))
            if e in cuts:
                dest = cuts[e]["start_frame"]
                check(next_start <= dest+start < dest+end <= cuts[e]["end_frame_exclusive"], "page crossing")
                row.update(new_start=dest+start, new_end=dest+end, start_cs=cs_for_frame(dest+start),
                           end_cs=cs_for_frame(dest+end))
                next_start = dest+end
            pages.append(row)
    check(sum(p["retained"] for p in pages) == 14, "edited text count")
    return pages

def overlap(a, b):
    total = np.count_nonzero(a | b)
    check(total, "empty mask")
    return np.count_nonzero(a & b)/total


def verify_caption_frames(clean, subbed, pages):
    visible = np.zeros(len(clean), dtype=bool)
    for p in pages:
        a, b = p["observed_start"], p["observed_end"]
        check(0 <= a < b <= len(clean) and not visible[a:b].any(), "colliding captions")
        visible[a:b] = True
    # Full presence checks plus explicit changes between touching pages.
    starts = {p["observed_start"] for p in pages}
    seams = {p["observed_end"] for p in pages} & starts
    keys = {k for n in seams for k in range(n-2, n+2)}
    sample = {}
    for a in range(0, len(clean), 64):
        mask = np.abs(clean[a:a+64, 130:].astype("i2")-subbed[a:a+64, 130:]) >= 70
        check(np.array_equal((mask.sum((1, 2)) > 140), visible[a:a+64]), "burn-in timing mismatch")
        sample.update({k: mask[k-a].copy() for k in keys if a <= k < a+len(mask)})
    for n in seams:
        check(overlap(sample[n-2], sample[n-1]) > .9 and overlap(sample[n], sample[n+1]) > .9
              and overlap(sample[n-1], sample[n]) < .6, "wrong page change")
    return len(seams)


def dark_spans(frames):
    dark = np.all(frames == 0, axis=(1, 2))
    return np.flatnonzero(np.diff(np.r_[False, dark, False])).reshape(-1, 2).tolist()


def source_grid(parts, loops, cuts, pins):
    known = geo.keyed(loops["events"], "event")
    sources, active, selected = {}, set(), set()
    for e, part in parts.items():
        parents = geo.keyed(known[e]["parent_z2d_schedules_in_gfdirection_order"], "parent_z2d")
        covered = set()
        for layer in part["layers"]:
            src = layer["source"]
            history.link(pins, Path(src["path"]), src["sha256"])
            idx = src["global_index"]
            check(sources.setdefault(idx, src) == src, "source identity drift")
            parent = parents[layer["parent_z2d"]]
            for seg in layer["loop_aware_render_segments"]:
                check(seg in parent["render_segments"] and seg["source_progression"] == "increment_1"
                      and 0 <= seg["source_start_frame"] <= seg["source_end_frame_inclusive"] < src["frame_count"]
                      and seg["source_end_frame_inclusive"]-seg["source_start_frame"]+1 ==
                      seg["event_end_frame_inclusive"]-seg["event_start_frame"]+1 == seg["frame_count"]
                      and parent["active_event_start_frame"] <= seg["event_start_frame"] <=
                      seg["event_end_frame_inclusive"] <= parent["active_event_end_frame_inclusive"],
                      "out of parent range")
                for j in range(seg["frame_count"]):
                    pair = (layer["parent_z2d"], seg["event_start_frame"]+j)
                    check(pair not in covered, "unexpected overlapping layers in a single parent")
                    covered.add(pair)
                    key = (idx, seg["source_start_frame"]+j)
                    active.add(key)
                    if e in cuts:
                        selected.add(key)
        check(covered == {(k, i) for k, p in parents.items() for i in
                          range(p["active_event_start_frame"], p["active_event_end_frame_inclusive"]+1)},
              "parent gap")
    for x in loops["parent_clock_excluded_occurrences"]:
        src = x["source"]
        history.link(pins, Path(src["path"]), src["sha256"])
        check(x["authored_event_start_frame"] > x["active_parent_end_frame_inclusive"] and
              sources.setdefault(src["global_index"], src) == src, "excluded within parent")
    check(len(sources) == 21 and selected == active and len(active) == 2164, "lost a scheduled source frame")
    result = []
    for i, ref in sorted(sources.items()):
        scheduled = {j for k, j in active if k == i}
        check(scheduled == set(range(len(scheduled))), "source hole")
        result.append(dict(index=i, source=ref["official_name"], sha256=ref["sha256"],
                           total_frames=ref["frame_count"], retained_source_frames=len(scheduled),
                           outside_parent_frames=ref["frame_count"]-len(scheduled)))
    check({x["index"]: x["outside_parent_frames"] for x in result if x["outside_parent_frames"]}
          == {2348: 20, 2349: 30}, "unclassified asset")
    return result


def playback(media, sound, pcm, pages):
    rows = []
    ordered = geo.keyed(media, "edition")
    for lang in ("none", "ja", "zh"):
        p = Path(ordered[lang]["review_file"])
        check(clock.packets(p, 2734) == sound["checks"][lang]["after"]
              and clock.stream_sha(p, "0:a:0") == sound["checks"][lang]["aac_sha256"], "audio revision")
        audio = clock.audio(p)
        score = clock.similarity(pcm, audio, sound["chapters"])
        y = np.frombuffer(geo.ao.media.decode(p), "u1").reshape(2734, 232, 416)
        if lang == "none":
            clean, seams = y, 0
        else:
            seams = verify_caption_frames(clean, y, pages)
            check(seams == 6, "unexpected number of adjacent caption pages")
        check(dark_spans(y) == [[1518, 1551]], "unexpected blackout")
        rows.append(dict(edition=lang, sha256=ordered[lang]["sha256"], audio_sha256=sha(audio.tobytes()),
                         audible_chapter_min_cosine=round(score, 8), frames_checked=len(y),
                         adjacent_page_transitions=seams, black_start=1518, black_end_exclusive=1551))
        del y
    check(len({x["audio_sha256"] for x in rows}) == 1, "different edition audio")
    return rows


def joins(cuts, coverage, cues, pages):
    new_edges = []
    sequence = list(cuts.values())
    for left, right in zip(sequence, sequence[1:]):
        e, f = left["event"], right["event"]
        a = left["end_frame_exclusive"]
        check(a == right["start_frame"], "adjacency drift")
        route_rows = [x["row"] for x in coverage if "|"+e+"|"+f+"|" in "|"+x["source"]+"|"]
        audio = [x["end"] for x in cues if x["event"] == e]
        pages_end = [p["new_end"] for p in pages if p["event"] == e]
        check(max(audio, default=0) <= a*SPF and max(pages_end, default=0) <= a, "cut through tail")
        new_edges.append(dict(left=e, right=f, frame=a, changed=left["old_end"] != right["old_start"],
                              native_rows="|".join(route_rows), left_audio_slack=a*SPF-max(audio) if audio else "",
                              left_text_slack=a-max(pages_end) if pages_end else ""))
    return new_edges


def audit(root):
    pins = {}
    receipt, coverage = geo.readback(root, pins, previous.OUT, V367, ["SUMMARY.json", "COVERAGE.csv"])
    check(receipt["status"] == "HOLD_REVIEW_AND_UPLOAD" and len(coverage) == 22, "hold missing")
    primary, media, _, _ = previous.get_review(root, pins)
    parts, sound = previous.evidence(primary, media, pins)
    prior, = sound["checks"]["none"]["picture_inputs"]
    history.link(pins, Path(prior["path"]), prior["sha256"])
    track, _ = pts.probe(Path(prior["path"]), 2734)
    check(track["time_base"] == "1/15360" and track["ticks_per_frame"] == 512
          and track["shifted_frames"] == track["min_ticks"] == track["max_ticks"] == 0,
          "unexpected input grid")
    folder = Path(sound["source_evidence"]["path"]).parent/"manifests"
    inputs = geo.pinned(pins, folder/"PRODUCTION_MANIFEST.json", previous.MANIFEST)["inputs"]

    def bound(name):
        ref = inputs[name]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])

    loops, voices = bound("loop_authority"), bound("audio_authority")
    binary = loops["exact_slot_binary"]
    history.link(pins, Path(binary["path"]), geo.duo.abi.GAME)
    cuts = recut(sound["chapters"], coverage)
    sources = source_grid(parts, loops, cuts, pins)
    ref = dict(path=str(folder/"EVENT_MANIFESTS.json"), sha256=previous.EVENTS)
    pcm, master, moved = audio_plan(sound, parts, binary, ref, cuts, voices["excluded_audio_rows"])
    pages = caption_plan(folder, parts, sound["chapters"], cuts, sound["mix"]["cues"])
    scripts = replay_scripts(root, folder, pages)
    edges = joins(cuts, coverage, moved, pages)
    changed = [x for x in edges if x["changed"]]
    check([x["frame"] for x in changed] == [336, 936] and all(x["native_rows"] for x in changed),
          "unverified splice")
    results = playback(media, sound, pcm, pages)
    tail, = [x for x in moved if x["event"] == "ac0917_006" and x["request"] == 865]
    start, end = 1518-497, 1551-497
    check(tail["start"] < start*SPF < tail["end"] <= end*SPF, "black interval does not contain tail")
    levels = np.sqrt(np.mean(master[start*SPF:end*SPF].astype("f8").reshape(end-start, -1)**2, axis=1))
    check(np.isfinite(levels).all() and np.all(levels > 0), "unexpected digital silence")
    pending = [p for p in pages if p["retained"]]
    holds = {e: parts[e]["final_frame_hold_frames"] for e in cuts if parts[e]["final_frame_hold_frames"]}
    check(holds == {"ac0917_001": 65, "ac0917_007": 7}, "unexpected held frames")
    check({p["observed_start_error"] for p in pages} == {0, 1}
          and {p["observed_end_error"] for p in pages} == {-1, 0, 1}, "unexpected subtitle shifts")
    summary = dict(status="INTERNAL_SPLICE_PLAN_ONLY", human_approved=False, publishable=False,
                   media_changes=0, review_changes=0, frames=2237, chapters=len(cuts), checked_paths=22,
                   scheduled_source_frames=2164, outside_parent_frames=50, retained_clips=len(moved),
                   retained_pcm_sha256=sha(master.tobytes()), retained_samples=len(master),
                   original_mix_sha256=sha(pcm.tobytes()), retained_subtitles_per_language=len(pending),
                   verified_changed_joins=[x["frame"] for x in changed],
                   old_script_late_starts=sum(x["start_error"] == 1 for x in pages),
                   old_late_starts=sum(x["observed_start_error"] == 1 for x in pages),
                   retained_old_late_starts=sum(x["observed_start_error"] == 1 for x in pending),
                   retained_old_end_errors=sum(x["observed_end_error"] != 0 for x in pending),
                   old_first_missing_at_renderer_frame=1551,
                   subtitle_filter="settb=1/30000,setpts=N*1000+1,ass=filename=FILE,settb=1/30,setpts=N",
                   black_tail_frames=len(levels), tail_peak_frame_rms_dbfs=round(float(20*np.log10(levels.max())), 4),
                   tail_samples=tail["end"]-start*SPF, hold_frames_after_edit=sum(holds.values()),
                   hold_frames_by_event=holds, old_video_pts_sha256=track["pts_sha256"],
                   unresolved="006 button clearance vs sound tail; 001 and 007 picture holds; 005 counter and additive FX")
    out = previous.policy.outputs(summary, pins, CUTS=list(cuts.values()), JOINS=edges, AUDIO=moved,
                                  SUBTITLES=pages, SOURCES=sources, PLAYBACK=results)
    out.update(scripts)
    out["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(out.items())
                                    if k != "SHA256SUMS.txt").encode()
    return out


def run(root, mode):
    out = audit(root)
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "report drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("preflight", "save", "verify"), required=True)
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
