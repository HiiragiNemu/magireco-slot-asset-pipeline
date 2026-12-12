"""Cross-check v19 NO-SUBTITLE chapter spans, exact decoded duplicates, and shared silent tails.

A shared tail is an editorial review target. Never mutate the source or assume a whole
chapter can be dropped merely because two intervals share a source/movie layer.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from . import report_final_media_history as report
from .audit_final_media_history import check, file_sha256, read, run, sha
from .build_ac0005_title_audio_revision import audio, verified

OUT = "final_chapter_reuse_v310_20261212"
SOURCES = {
    "ac4901": ("no_bgm_editions_v202_ac4901_exhaustive_native416_20260824/manifests/UNIT_MANIFESTS.json",
               "71A1C0089A8B6E55858C3C2FD3BCA5507FF3EF08DAEEFADAB78D645A25303114"),
    "ac0915": ("ac0915_route_dedup_authority_v181_20260824/AC0915_ROUTE_DEDUP_AUTHORITY.json",
               "F6852391DA59F537482169B99565C29FD651069841CBB36BA1C32DC387DDAD37"),
    "ac4902": ("ac4902_route_dedup_authority_v190_20260824/AC4902_ROUTE_DEDUP_AUTHORITY.json",
               "7E982AC7B45B5BB178E938986E812769762BAC6001303B889C719F95A269CCE8"),
}


def boundaries(group, path, frames, pins):
    """Edit cuts need not equal the number of game events or distinct outcomes."""
    fam = group["family"]
    ref = group["evidence"]
    kind = ref["kind"]
    p = Path(ref["path"])
    report.link(pins, p, ref["sha256"])
    obj = read(p)
    result = []
    if kind in {"exhaustive_unique_longform_verification", "chapter_padding_revision"}:
        if kind == "chapter_padding_revision":
            p = verified(obj["source_evidence"])
            report.link(pins, p)
        snap = p.parent / "PLAN_SNAPSHOT.json"
        report.link(pins, snap)
        plan = read(snap)
        editions = [z["sources"] for z in plan["editions"]]
        pairs = [(x["event"], x["video_frames"]) for x in editions[0]]
        check(all([(x["event"], x["video_frames"]) for x in src] == pairs for src in editions),
              f"edition schedule mismatch {fam}")
        offset = 0
        for unit, n in pairs:
            result.append((offset, offset+n, unit))
            offset += n
        if kind == "chapter_padding_revision":
            check([0] + [end*1600 for _, end, _ in result] == obj["sample_boundaries"], "padding drift")
    elif kind in {"title_se_revision", "standby_source_collection", "countdown_all_results"}:
        meta = json.loads(run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", str(path)]))
        for ch in meta["chapters"]:
            start, end = (round(float(ch[n + "_time"])*30) for n in ("start", "end"))
            result.append((start, end, fam + ":" + ch["tags"]["title"]))
        check(len(result) == {"ac0005": 2, "ac4001": 5, "ac4913": 4}[fam], "chapter table drift")
    else:
        if fam in {"ac4901", "ac6007"}:
            p = p.parent / "manifests/PRODUCTION_MANIFEST.json"
        elif kind in {"production_verification_media", "ranch_voice_captions"}:
            if fam == "ac1102":
                p = verified(obj["source_evidence"])
                report.link(pins, p)
            p, = p.parent.glob("*/manifests/family_editions_manifest.json")
        elif kind == "batch_review_ready_single_canonical":
            p = p.parent / "manifests/family_editions_manifest.json"
        report.link(pins, p)
        source = read(p)
        for x in source.get("chapters") or source["timeline"]:
            result.append((x["start_frame"], x.get("end_frame_exclusive", x.get("end_frame")),
                           x.get("unit_id") or x.get("event") or x.get("cut")))
    validate_spans(result, frames)
    return result


def validate_spans(spans, frames):
    edge = 0
    for i, j, key in spans:
        check(i == edge and j > i and key, f"invalid cut {i}..{j} {key}")
        edge = j
    check(edge == frames > 0, f"timeline ends at {edge}, expected {frames}")


def picture_clock(layers, length, pins, underlay=""):
    """Retain all active layers, exact source frame/alpha source, order and transform."""
    clock = [[("fixed_predecessor", underlay)] if underlay else [] for _ in range(length)]
    for layer in layers:
        src = layer["source"]
        stamp = report.link(pins, Path(src["path"]), src["sha256"])
        transform = json.dumps({k: layer[k] for k in (
            "output_rect_xywh", "virtual_layer_rect_ltrb", "physical_viewport_crop_ltrb",
            "authored_blend_enum", "effective_renderer_state", "renderer_contract")}, sort_keys=True)
        intervals = layer.get("loop_aware_render_segments")
        if intervals is None:
            check(layer["frame_policy"]["mode"] in {"consume_exact_authored_span",
                  "trim_exact_official_source_to_authored_z2d_span"}, "unknown playback policy")
            intervals = [dict(event_start_frame=layer["event_start_frame"],
                              event_end_frame_inclusive=layer["event_end_frame_inclusive"],
                              source_start_frame=0, source_progression="increment_1")]
        for seg in intervals:
            first = seg["source_start_frame"]
            i, j = seg["event_start_frame"], seg["event_end_frame_inclusive"]+1
            check(seg["source_progression"] == "increment_1" and 0 <= i < j <= length
                  and 0 <= first and first+j-i <= src["frame_count"], "bad layer schedule")
            check(seg.get("source_end_frame_inclusive", first+j-i-1) == first+j-i-1, "source end drift")
            for f in range(i, j):
                clock[f].append((stamp, first+f-i, transform))
    return [tuple(x) for x in clock]


def suffix(a, b):
    """Consume only a trailing run of identical nonempty visual stacks."""
    total = 0
    for x, y in zip(reversed(a), reversed(b)):
        if not x or x != y:
            break
        total += 1
    return total


def shared_quiet_window(a, b, length):
    """Return [start,end) within the aligned suffix. Do not count AAC pre-echo at a cut."""
    if length < 30:
        return None
    quiet = a[-length:] & b[-length:]
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False]))
    return max(((int(i), int(j)) for i, j in zip(edges[::2], edges[1::2]) if j-i >= 30),
               default=None, key=lambda pair: pair[1]-pair[0])


def layers_for(fam, manifest, key):
    if fam == "ac4901":
        row = manifest[key]
        return row["layers"], row["subtitles"], row["underlay_event"]
    row = manifest["canonical_signature_payloads"][key]
    return (row["visual"]["layers_in_exact_render_order"],
            row["audio_and_subtitles"]["subtitles"], "")


def audit_tails(root, fam, spans, pictures, pcm, pins):
    name, h = SOURCES[fam]
    p = root / name
    report.link(pins, p, h)
    manifest = read(p)
    previous = []
    for start, end, key in spans:
        n = end-start
        layers, captions, underlay = layers_for(fam, manifest, key)
        clock = picture_clock(layers, n, pins, underlay)
        # Verify digital silence in the actual decoded stereo output, including codec tails.
        samples = pcm[start*1600:end*1600]
        quiet = ~np.any(samples.reshape(n, 1600, 2) != 0, axis=(1, 2))
        last_caption = max(((int(x["end_ms"])*30+999)//1000 for x in captions), default=0)
        quiet[:last_caption] = False
        candidates = []
        for older, other_end, other_clock, other_quiet in previous:
            same = suffix(clock, other_clock)
            interval = shared_quiet_window(quiet, other_quiet, same)
            if interval is None:
                continue
            lo, hi = interval
            a, b, shared = other_end-same+lo, end-same+lo, hi-lo
            same_decode = sum(x == y for x, y in zip(pictures[a:a+shared], pictures[b:b+shared]))
            # Do not mark a static hold as a repeated moving segment.
            if same_decode < 30 or len(set(pictures[b:b+shared])) < 12:
                continue
            candidates.append(dict(family=fam, prior_unit=older, later_unit=key, earlier_start_frame=a,
                                   later_start_frame=b, later_end_exclusive=b+shared, shared_stack_frames=same,
                                   silent_caption_free_frames=shared, decoded_equal_frames=same_decode,
                                   seconds=round(shared/30, 6), verdict="REVIEW_SHARED_TAIL_KEEP_VARIANT"))
        if candidates:
            yield max(candidates, key=lambda t: (t["silent_caption_free_frames"], t["decoded_equal_frames"]))
        previous.append((key, end, clock, quiet))


def verify_file(path, entry):
    check(file_sha256(path) == entry["sha256"], f"file drift {path}")
    raw = run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0:v:0",
               "-fps_mode", "passthrough", "-f", "framehash", "-hash", "sha256", "-"])
    pictures = [bytes.fromhex(line.rsplit(b",", 1)[1].decode().strip()) for line in raw.splitlines()
                if line and not line.startswith(b"#")]
    pcm = audio(path)
    check(len(pictures) == int(entry["frames"]) and sha(b"".join(pictures)) == entry["video_sha256"]
          and sha(pcm) == entry["pcm_sha256"] and len(pcm) >= len(pictures)*1600, "v309 decode mismatch")
    return pictures, pcm


def build(root):
    prior = root / report.qa.OUTPUT
    pins = {}
    sums = prior / "SHA256SUMS.txt"
    report.link(pins, sums, "036F007A413BFA343569237D41689FB69E48028506AA5DD28196E0183A753F53")
    index = prior / "MEDIA.csv"
    report.link(pins, index, next(x.split()[0] for x in sums.read_text().splitlines() if x.endswith("  MEDIA.csv")))
    current = {x["sha256"]: x for x in read(index) if x["current_v19"] == "True"
               and x["edition"] in {"none", "material"}}
    check(len(current) == 35, "unexpected v19 coverage")
    known, cuts, tails = {}, [], []
    for group in report.read_plan(report.PLAN)["groups"]:
        f = group["family"]
        entry, = [current[x["sha256"]] for x in group["media"] if x["sha256"] in current]
        p = Path(entry["canonical_for_audit"])
        check(entry["family"].split("_")[0] == f, f"media drift {f}")
        spans = boundaries(group, p, int(entry["frames"]), pins)
        frames, sound = verify_file(p, entry)
        for i, (start, end, key) in enumerate(spans):
            video_hash = sha(b"".join(frames[start:end]))
            pcm_hash = sha(sound[1600*start:1600*end])
            label = f"{f}:{i+1}"
            pair = (video_hash, pcm_hash)
            cuts.append(dict(family=f, order=i+1, unit=key, edition=entry["edition"], mp4_sha256=entry["sha256"],
                             first_frame=start, end_frame_exclusive=end, frames=end-start, video_sha256=video_hash,
                             nominal_pcm_sha256=pcm_hash, same_av_as=known.get(pair, "")))
            known.setdefault(pair, label)
        if f in SOURCES:
            tails.extend(audit_tails(root, f, spans, frames, sound, pins))
        del frames, sound
    stats = dict(families=len(current), cuts=len(cuts), unique_decoded_av=len(known), exact_duplicates=len(cuts)-len(known),
                 total_frames=sum(z["frames"] for z in cuts), shared_tails={}, technical_only=True,
                 source_modified=False, new_approval=False)
    for fam in SOURCES:
        found = [t for t in tails if t["family"] == fam]
        stats["shared_tails"][fam] = dict(later_units=len(found),
            frames=sum(x["silent_caption_free_frames"] for x in found),
            matching_decoded_frames=sum(x["decoded_equal_frames"] for x in found))
    check(tails, "expected positive shared-tail controls")
    return stats, {"CUTS.csv": report.csv_bytes(cuts), "TAILS.csv": report.csv_bytes(tails),
                   "INPUTS.json": report.json_bytes(pins), "SUMMARY.json": report.json_bytes(stats)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--publish-report", action="store_true")
    args = parser.parse_args()
    stats, artifacts = build(args.root)
    print(json.dumps(stats))
    if args.publish_report:
        out = args.root / OUT
        out.mkdir(exist_ok=True)
        artifacts["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(artifacts.items())).encode()
        report.save(out, artifacts)
        print("SHA256SUMS", file_sha256(out / "SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
