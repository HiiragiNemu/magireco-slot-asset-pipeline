"""Revalidate potential shared endings against the v20 audio and source clock.

Produces comparison intervals, not an automatic cut list. Frames are zero-based,
end-exclusive. The two-frame guard is a margin for review, not a runtime offset.
"""
import argparse
import re
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_final_chapter_reuse as chapters
from . import audit_final_subtitle_windows as subtitles
from . import repair_native416_mix_headroom as repair
from . import report_final_media_history as history
from .audit_final_media_history import check, file_sha256, read, sha
from .build_ac0005_title_audio_revision import audio, frames
from .rebuild_native416_sample_clock import SPF, clean, packets, stream_sha

OUT = "native416_shared_endings_v315_20261212"
INDEX = "274EF3257E4585BDA50C6FFDE92D11DF5CA9D2B84EFF514B7F9EF40AC4A42FBA"
PLAN = "B67D6913E11641C90C72C8EF8BA20165A18FAA664B549603A4FD628BFB309069"
PICTURE = "F7034199E1315B1538DAF3DA43D44475A667A55AAB4960CAFD22337765E49255"
LUMA = "BBA1CB568273097532F2DBA8056A11D1938C038CFBD3C1A31C5EFA2450E5B9C1"
CUES = "9A9EF981ECD66D048B71CFA984E697AFD8C3F3AA4C3D7D30B57DB26BB1AE020D"
GUARDS = "E67E0E073878FEB70450B1A56212659829A7C3C948CD078F322D41F355B07FBB"


def pinned(pins, path, digest):
    history.link(pins, path, digest)
    return read(path)


def verify_release(root, pins, *, current=repair.RELEASE, current_sha=INDEX,
                   previous="authority_v19_35families_20261212", previous_sha=repair.INDEX,
                   plan=repair.V20, plan_sha=PLAN, changed_families=repair.TARGETS):
    path = root/"manual_review_native416_authoritative_longforms"/"releases"/current
    index = pinned(pins, path/"HUMAN_REVIEW_INDEX.json", current_sha)
    old = pinned(pins, path.parent/previous/"HUMAN_REVIEW_INDEX.json", previous_sha)
    history.link(pins, plan, plan_sha)
    before = {(x["family"], x["edition"]): x for x in old}
    keyed = {(x["family"], x["edition"]): x for x in index}
    check(len(index) == len(keyed) == len(old) == len(before) == 79 and keyed.keys() == before.keys()
          and set(changed_families) <= {f for f, _ in keyed}, "media scope")
    records = []
    all_sha = set()
    for (f, e), item in keyed.items():
        prior = before[f, e]
        path, source = Path(item["review_file"]), Path(item["source_file"])
        check(path.samefile(source) and not re.search(
            r"superseded|with_bgm|quarantine", str(source), re.I), "bad link")
        check(f not in history.HOLD and item["audio_profile"] in {"no_bgm", "silent"}
              and item["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and item["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES", "unexpected promotion")
        history.link(pins, source, item["sha256"])
        changed = item["sha256"] != prior["sha256"]
        check(changed == (f in changed_families) and (changed or source.samefile(prior["source_file"])),
              "unexpected replacement")
        check((item["width"], item["height"], item["fps"]) == (416, 232, "30/1")
              and item["frame_count"] == prior["frame_count"], "native format")
        grid = packets(source, item["frame_count"])
        check(clean(grid) and grid["end_error_samples"] == 0, f"non-grid AAC {f} {e} {grid}")
        check(item["sha256"] not in all_sha, "duplicate file")
        all_sha.add(item["sha256"])
        old_sha, new_sha = "", ""
        if changed:
            history.link(pins, Path(prior["source_file"]), prior["sha256"])
            old_sha, new_sha = (stream_sha(Path(record["source_file"]), "v:0") for record in (prior, item))
            check(old_sha == new_sha, "video changed")
        records.append(dict(family=f, edition=e, changed=changed, sha256=item["sha256"],
                            prior_sha256=prior["sha256"], previous_video=old_sha, new_video=new_sha,
                            source=source, review=path, **grid))
    return records, index


def exclusive_sample_end(cues, start, end):
    last = 0
    for cue in cues:
        lo, length = cue["destination_sample"], cue["samples"]
        check(cue["bus"] in {"VOICE", "SE"} and start*SPF <= lo and length > 0
              and lo+length <= end*SPF, "invalid cue")
        last = max(last, (lo+length+SPF-1)//SPF-start)
    return last


def terminal_layer(layers, length):
    """First frame after which only the recognized closing source remains."""
    endings, floor = [], 0
    for layer in layers:
        segments = layer.get("loop_aware_render_segments") or [layer]
        last = max(s["event_end_frame_inclusive"] for s in segments)+1
        if last == length:
            endings.append(layer)
        else:
            floor = max(floor, last)
    if len(endings) != 1:
        return length, "complex"
    layer, = endings
    name = layer["source_name"]
    if not name.endswith(("_LP", "_LP_MR")) and name != "ac8005_kyo_hatten":
        return length, "not_terminal_lp_or_shared_result"
    return max(floor, layer["event_start_frame"]), name


def interval(prior, later):
    """Compare only the common terminal clock, protecting BOTH variants."""
    run = chapters.suffix(prior["clock"], later["clock"])
    if run < 30:
        return None
    allowed = min(run, *(len(v["clock"])-v["protected"] for v in (prior, later)))
    # Always leave the terminal boundary (incl. possible AAC pre-echo) alone.
    if allowed < 34:
        return (run, 0, 0)
    mask = prior["quiet"][-allowed:] & later["quiet"][-allowed:]
    candidates = [(i+2, j-2) for i, j in subtitles.runs(mask) if j-i >= 34]
    if not candidates:
        return (run, 0, 0)
    i, j = max(candidates, key=lambda t: t[1]-t[0])
    return (run, allowed-i, allowed-j)


def comparisons(records, f, guard, hashes):
    """A selected comparison never supplies the reference for another one."""
    keep, output = [], []
    for v in records:
        k, end = v["unit"], v["end"]
        options = []
        for old in keep:
            match = interval(old, v)
            if match is not None:
                n, start, stop = match
                options.append((start-stop, n, old, start, stop))
        result = dict(family=f, unit=k, start=v["start"], end=end, terminal=v["terminal"],
                      initial_82=k in guard,
                      protected_before=v["protected"], audio_end=v["audio_end"], text_end=v["text_end"],
                      terminal_start=v["terminal_start"], old_review_frames=guard.get(k, 0),
                      used_as_underlay=v["as_underlay"], reference="", aligned_stack_frames=0,
                      reference_first="", reference_end="", later_first="", later_end="",
                      compare_frames=0, equal_decoded_frames=0, disposition="KEEP_FIRST_OR_DISTINCT")
        if options:
            length, n, old, a, b = max(options, key=lambda t: (t[0], t[1]))
            result.update(reference=old["unit"], aligned_stack_frames=n,
                          disposition="KEEP_SHORT_AUDIO_TEXT_OR_DIFFERENT_LAYERS")
            if length:
                p, q = old["end"]-a, old["end"]-b
                u, w = end-a, end-b
                check(old["start"] <= p < q <= v["start"] <= u < w <= end, "comparison overlap")
                check(old["clock"][p-old["start"]:q-old["start"]] ==
                      v["clock"][u-v["start"]:w-v["start"]], "clock drift")
                equal = sum(x == y for x, y in zip(hashes[p:q], hashes[u:w], strict=True))
                result.update(reference_first=p, reference_end=q, later_first=u, later_end=w,
                              compare_frames=length, equal_decoded_frames=equal)
                if v["as_underlay"]:
                    result["disposition"] = "KEEP_PREDECESSOR_REFERENCE"
                elif equal < 30 or len(set(hashes[u:w])) < 12:
                    result["disposition"] = "INVESTIGATE_SOURCE_ONLY"
                else:
                    result["disposition"] = "COMPARE_NO_CUT_AUTHORITY"
        if result["disposition"].startswith("KEEP_"):
            keep.append(v)
        output.append(result)
    retained = {v["unit"] for v in keep}
    check(all(o["reference"] in retained for o in output if o["reference"]), "chained removal")
    return output


def audit_family(base, f, index, pins, raw_cuts, luma, schedule, guarded):
    ver = {x["edition"]: x for x in index if x["family"] == f}
    check(set(ver) == {"none", "ja", "zh"}, "missing edition")
    row = ver["none"]
    media = Path(row["source_file"])
    report = pinned(pins, Path(row["evidence_path"]), row["evidence_sha256"])
    mix = report["mix"]
    track = audio(media)
    check(len({stream_sha(Path(x["source_file"]), "a:0") for x in ver.values()}) == 1, "audio differs")
    if f == "ac4901":
        check(sha(track) == report["audio_check"]["decoded_pcm_sha256"], "repaired audio drift")
    samples = row["frame_count"]*SPF
    check(samples <= len(track) < samples+1024 and luma.shape == (row["frame_count"], 3), "decode size")
    silent = ~np.any(track[:samples].reshape(-1, SPF, 2) != 0, axis=(1, 2))
    quiet = silent & ~np.any(luma >= 10, axis=1)
    del track
    hashes = [bytes.fromhex(line.rsplit(b",", 1)[1].decode().strip()) for line in frames(media).splitlines()
              if line and not line.startswith(b"#")]
    check(len(hashes) == row["frame_count"], "frame count")
    name, digest = chapters.SOURCES[f]
    source = pinned(pins, base/name, digest)
    entries = source if f == "ac4901" else source["canonical_signature_payloads"]
    ancestry = {row.get("underlay_event") for row in entries.values() if row.get("underlay_event")}
    check(len(ancestry) == (18 if f == "ac4901" else 0), "underlay drift")
    cuts = [c for c in raw_cuts if c["family"] == f]
    rows = [(int(c["first_frame"]), int(c["end_frame_exclusive"]), c["unit"]) for c in cuts]
    chapters.validate_spans(rows, len(hashes))
    check(set(entries) == {k for _, _, k in rows} and len(rows) == len(entries), "unit drift")
    cues = mix["cues"]
    counts = Counter(c["chapter"] for c in cues)
    check(all(1 <= k <= len(rows) for k in counts), "unbound cues")
    text = [x for x in schedule if x["family"] == f]
    result, text_grid = [], []
    for i, (a, b, k) in enumerate(rows, 1):
        check(sha(b"".join(hashes[a:b])) == cuts[i-1]["video_sha256"], "v19 frame mismatch")
        layers, caps, under = chapters.layers_for(f, source, k)
        clock = chapters.picture_clock(layers, b-a, pins, under)
        visual = entries[k].get("visual", entries[k])
        cue_rows = [c for c in cues if c["chapter"] == i]
        speech = sorted(c.get("request", c.get("request_id")) for c in cue_rows if c["bus"] == "VOICE")
        check(speech == sorted(c["voice_request_id"] for c in caps), "unmatched VOICE request")
        last = exclusive_sample_end(cue_rows, a, b)
        nodes = visual.get("non_movie_text_nodes", visual.get("non_movie_text_z2d_nodes", []))
        cap_end = max([0] + [round(c["end_ms"]*.03) for c in caps]
                      + [x["event_global_end_frame_inclusive"]+1 for x in nodes])
        for c in caps:
            text_grid.append((a+c["start_frame"], a+round(c["end_ms"]*.03)))
        floor, name = terminal_layer(layers, b-a)
        barrier = max(floor, last, cap_end)
        if visual["runtime_symbolic_nodes"] or under:
            barrier = b-a
        result.append(dict(unit=k, start=a, end=b, clock=clock, quiet=quiet[a:b], terminal=name,
                           protected=barrier, audio_end=last, text_end=cap_end,
                           as_underlay=k in ancestry, terminal_start=floor))
    check(text_grid == [(int(c["first_frame"]), int(c["end_exclusive"])) for c in text], "subtitle drift")
    targets = {g["later_unit"]: int(g["remaining_nonchained_frames"]) for g in guarded if g["family"] == f}
    rows = comparisons(result, f, targets, hashes)
    check(set(targets) <= set(entries), "missing prior comparisons")
    return rows, dict(units=len(rows), cues=len(cues), subtitle_windows=len(text),
                      dispositions=dict(Counter(x["disposition"] for x in rows)),
                      frames_by_disposition={key: sum(x["compare_frames"] for x in rows if x["disposition"] == key)
                                             for key in sorted({x["disposition"] for x in rows})})


def run(root):
    pins = {}
    release, index = verify_release(root, pins)
    cuts = pinned(pins, root/chapters.OUT/"CUTS.csv", PICTURE)
    metrics = pinned(pins, root/subtitles.OUT/"LUMA_COUNTS.json", LUMA)
    cues = pinned(pins, root/subtitles.OUT/"CUES.csv", CUES)
    guard = pinned(pins, root/subtitles.OUT/"GUARDED_TAILS.csv", GUARDS)
    output, summary = [], {}
    for f in sorted(chapters.SOURCES):
        rows, stats = audit_family(root, f, index, pins, cuts, np.array(metrics[f]), cues, guard)
        output.extend(rows)
        summary[f] = stats
        print(f, stats, flush=True)
    check(len(output) == 286 and sum(v["cues"] for v in summary.values()) == 567
          and sum(v["subtitle_windows"] for v in summary.values()) == 111
          and sum(x["initial_82"] for x in output) == 82
          and sum(x["old_review_frames"] for x in output) == 8628, "comparison scope")
    report = dict(files=len(release), unchanged=sum(not x["changed"] for x in release), family_checks=summary,
                  permission_to_cut=False, owner_approved=False, upload_allowed=False,
                  global_clock="AAC packet start and end; not mouth sync or real-device timing")
    return {"SUMMARY.json": history.json_bytes(report), "INPUTS.json": history.json_bytes(pins),
            "ENDING_REVIEW.csv": history.csv_bytes(output), "RELEASE_CHECK.csv": history.csv_bytes(release)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    root = args.root.resolve(strict=True)
    data = run(root)
    data["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(data.items())).encode()
    if args.save:
        path = root/OUT
        path.mkdir(exist_ok=True)
        history.save(path, data)
        print(path, file_sha256(path/"SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
