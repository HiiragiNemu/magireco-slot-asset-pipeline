"""Find potential transformation matches in a local reference, never certify an HD master."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_slot_hd_comparison as anchor
from . import build_ac7108_story_review as unrelated
from .audit_final_media_history import check, sha, file_sha256

OUT = "slot_hd_locator_v428_20261214"
V425 = "B47C0A27A971B85A9570579DC996BBEC673D605DCCAF153ABEF41AB329ABC019"
V427 = "B446478912DD0ADBE09E154A5D6E9EBD6AA82AE1CCF4E4DC99FA61CB9119DF43"
W, H = anchor.W, anchor.H
LIMIT = 30_000
# Search tolerance only, NOT a certificate that two clips are interchangeable.
BITS, TOLERANCE = 56, 2/30
LOCAL = ["-protocol_whitelist", "file", "-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm"]
READY = "REVIEW_ALIGNMENT_ONLY"


def video_info(info):
    check(len(info["streams"]) == 1, "need a single video stream")
    v = info["streams"][0]
    w, h = v["width"], v["height"]
    check(W <= w <= 4096 and H <= h <= 2160 and 1.74 <= w/h <= 1.82 and
          v.get("sample_aspect_ratio") == "1:1" and not v.get("tags", {}).get("rotate") and
          not any("rotation" in x or "displaymatrix" in x for x in v.get("side_data_list", [])),
          "geometry, aspect ratio or rotation needs manual inspection")
    frames = info["frames"]
    check(5 <= len(frames) <= LIMIT and all((f["width"], f["height"]) == (w, h) and
          isinstance(f.get("pts"), int) and not f.get("interlaced_frame") for f in frames), "invalid frames")
    ts = np.array([f["pts"] for f in frames], dtype=np.int64)
    tick = Fraction(v["time_base"])
    check(tick > 0 and np.all(ts[1:] > ts[:-1]) and int(ts[-1])-int(ts[0]) < 2**63,
          "invalid presentation clock")
    seconds = (ts-ts[0])*float(tick)
    check(0 < seconds[-1] <= 600, "use a reference excerpt of at most ten minutes")
    meta = dict(width=w, height=h, raster_at_least_720p=w >= 1280 and h >= 720,
                codec=v["codec_name"], frames=len(ts), rate=v["avg_frame_rate"], time_base=str(tick),
                start_pts=int(ts[0]), last_seconds=round(float(seconds[-1]), 6), pts_sha256=sha(ts.astype("<i8")))
    return meta, seconds


def inspect_local(path):
    query = ("stream=codec_name,width,height,time_base,avg_frame_rate,sample_aspect_ratio:stream_tags=rotate:"
             "stream_side_data=rotation,displaymatrix:frame=width,height,pts,interlaced_frame")
    cmd = ["ffprobe", "-v", "error", *LOCAL, "-select_streams", "v", "-read_intervals", f"%+#{LIMIT+1}",
           "-show_entries", query, "-of", "json", str(path)]
    return video_info(json.loads(subprocess.check_output(cmd, timeout=150)))


def codes(path, n):
    # Only 416x232 Y samples enter memory. No frame files, audio, playback or encoding.
    cmd = [*anchor.card.cz.old.FF, "-xerror", *LOCAL, "-noautorotate", "-i", str(path),
           "-map", "0:v:0", "-vf", f"extractplanes=y,scale={W}:{H}:flags=area",
           "-fps_mode", "passthrough", "-pix_fmt", "gray", "-frames:v", str(n+1), "-f", "rawvideo", "-"]
    result = []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as decoder:
        try:
            for _ in range(n):
                raw = decoder.stdout.read(W*H)
                check(len(raw) == W*H, "short picture")
                y = np.frombuffer(raw, np.uint8).reshape(H, W)
                result.append(int.from_bytes(anchor.gradient(y).tobytes(), "big"))
            check(not decoder.stdout.read(1), "unaccounted picture")
            check(decoder.wait(timeout=30) == 0, "decode error")
        finally:
            if decoder.poll() is None:
                decoder.kill()
                decoder.wait()
    return result


def locate(points, seconds, fingerprints):
    """Find a constant shift over five independent windows, allowing repeated in-shot stills."""
    check(len(seconds) == len(fingerprints) and len(points) == 5 and
          [int(x["fifth"]) for x in points] == [1, 2, 3, 4, 5], "invalid reference")
    hits = []
    for point in points:
        code = int(point["source_code"], 16)
        check(code.bit_count() >= 100, "insufficient anchor contrast")
        costs = np.fromiter(((code ^ f).bit_count() for f in fingerprints), np.int32)
        hit = np.flatnonzero(costs <= BITS)
        hits.append((hit, seconds[hit]-int(point["local_frame"])/30, costs[hit]))
    candidates = []
    # Start with the sparsest anchor. Refuse long constant or periodic low-information samples.
    seed = min(hits, key=lambda z: len(z[0]))
    if len(seed[0]) > 500:
        return "AMBIGUOUS", []
    for t in seed[1]:
        match = []
        for indices, offsets, costs in hits:
            options = np.flatnonzero(np.abs(offsets-t) <= TOLERANCE+1e-9)
            if not len(options):
                break
            j = min(options, key=lambda k: (costs[k], abs(offsets[k]-t)))
            match.append((int(indices[j]), float(offsets[j]), int(costs[j])))
        if len(match) == 5 and all(x[0] < y[0] for x, y in zip(match, match[1:])):
            spread = max(x[1] for x in match)-min(x[1] for x in match)
            if spread <= TOLERANCE+1e-9:
                candidates.append((sum(x[2] for x in match), spread, match))
    if not candidates:
        return "NO_FIVE_POINT_ALIGNMENT", []
    _, _, best = min(candidates)
    if any(abs(m[0][1]-best[0][1]) > .25 for _, _, m in candidates):
        return "AMBIGUOUS", []
    return READY, best


def evaluate(path, digest, main, anchors):
    check(path.is_absolute() and not str(path).startswith(("\\\\", "//")) and
          not path.is_symlink() and path.is_file() and
          path.suffix.lower() in (".mp4", ".mkv", ".mov", ".webm") and
          not str(path.resolve()).startswith("\\\\"), "expected an absolute local video path")
    before = path.stat()
    check(file_sha256(path) == digest, "candidate hash")
    media, seconds = inspect_local(path)
    fingerprints = codes(path, len(seconds))
    after = path.stat()
    check((before.st_size, before.st_mtime_ns, before.st_ino) == (after.st_size, after.st_mtime_ns, after.st_ino),
          "candidate changed")
    rows = []
    for item in main:
        points = [x for x in anchors if x["event"] == item["event"]]
        state, match = locate(points, seconds, fingerprints)
        row = dict(event=item["event"], title=item["title"], status=state,
                   frames=[x[0] for x in match], pts_seconds=[round(float(seconds[x[0]]), 6) for x in match],
                   bits=[x[2] for x in match], estimated_start=None, estimated_end=None)
        if match:
            shift = float(np.median([x[1] for x in match]))
            end = shift+int(item["main_frames"])/30
            row.update(estimated_start=round(shift, 6), estimated_end=round(end, 6))
            if shift < -TOLERANCE or end > seconds[-1]+TOLERANCE:
                row["status"] = "PARTIAL_WINDOW_ONLY"
        rows.append(row)
    return dict(path=str(path), sha256=digest, media=media, results=rows, native_hd_verified=False,
                same_cut_verified=False, replacement_approved=False, source_untouched=True)


def baseline(root, pins):
    main, anchors = anchor.geo.readback(root, pins, anchor.OUT, V425, ["MAIN.csv", "ANCHORS.csv"])
    check(len(main) == len({x["event"] for x in main}) == 10 and len(anchors) == 50, "reference inventory")
    return main, anchors


def controls(root):
    pins = {}
    main, anchors = baseline(root, pins)
    outputs = {}
    for label, module, manifest in (("positive", anchor.collection, anchor.V422), ("negative", unrelated, V427)):
        editions, = anchor.geo.readback(root, pins, module.OUT, manifest, ["EDITIONS.csv"])
        row, = [x for x in editions if x["edition"] == "none"]
        path = root/module.OUT/(module.FILE if label == "positive" else module.FILES["none"])
        check(str(path) == row["path"], "fixture redirect")
        report = evaluate(path, row["sha256"], main, anchors)
        pins[str(path)] = row["sha256"]
        for result, x in zip(report["results"], main, strict=True):
            if label == "positive":
                check(result["status"] == READY and
                      abs(result["estimated_start"]-int(x["review_start"])/30) <= TOLERANCE,
                      f"did not recover {result}")
            else:
                check(result["status"] == "NO_FIVE_POINT_ALIGNMENT", "unrelated clip matched")
        outputs[label] = report
    summary = dict(positive=10, negative=10, maximum_bit_changes=max(max(x["bits"]) for x in
                   outputs["positive"]["results"]), threshold_bits=BITS, offset_tolerance=TOLERANCE,
                   anchor_sha256=V425, external_references=0, native_hd_verified=0, approved=False, media_writes=0)
    out = {"SUMMARY.json": anchor.history.json_bytes(summary), "INPUTS.json": anchor.history.json_bytes(pins),
           "CONTROLS.json": anchor.history.json_bytes(outputs)}
    out["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(out.items())).encode()
    return out


def run(root, mode):
    artifacts, target = controls(root), root/OUT
    if mode == "save" and not target.exists():
        with TemporaryDirectory(dir=root, prefix="locator_") as tmp:
            stage = Path(tmp)/OUT
            stage.mkdir()
            anchor.history.save(stage, artifacts)
            check(not target.exists(), "concurrent release")
            stage.rename(target)
    if mode != "preflight":
        check(not target.is_symlink() and target.resolve(strict=True).parent == root and
              set(target.iterdir()) == {target/k for k in artifacts} and
              all(not (target/k).is_symlink() and (target/k).read_bytes() == v for k, v in artifacts.items()),
              "altered controls")
    print(artifacts["SUMMARY.json"].decode(), sha(artifacts["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify", "compare"))
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    if args.mode == "compare":
        check(args.candidate and args.sha256, "supply one local path and its hash")
        result = evaluate(args.candidate, args.sha256.upper(), *baseline(root, {}))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        check(not args.candidate and not args.sha256, "use compare for a candidate")
        run(root, args.mode)
