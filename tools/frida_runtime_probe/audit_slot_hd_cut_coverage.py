"""Challenge apparent five-point matches with a full clock and luma signature check. No output video."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_slot_hd_locator as loc
from .audit_final_media_history import check, sha

anchor, history = loc.anchor, loc.anchor.history
OUT = "slot_hd_cut_coverage_v431_20261214"
V428 = "F0CE358004AA9014A03866D4AE02EB6D601D5C25563370C01AACF1E845F0F41B"
STEP = 1/30
# A strict diagnostic for a matching edit sampled at 30 Hz, not a content or native-HD classifier.
PTS_SNAP = .001  # One millisecond for timestamp quantization, not a retiming allowance.
ALIGNED = "FULL_GRID_LUMA_CONSISTENT_REVIEW_ONLY"
CHANGE = "PICTURE_DIFFERENCE_REVIEW"
CLOCK = "TIMELINE_DIFFERENCE_REVIEW"


def spans(indices):
    """Compact half-open intervals with local 30 Hz coordinates."""
    result = []
    for i in indices:
        if result and result[-1][1] == i:
            result[-1][1] += 1
        else:
            result.append([i, i+1])
    return result


def coverage(reference, seconds, codes, start):
    n = len(reference)
    check(len(seconds) == len(codes) > 0 and n > 0 and seconds.ndim == 1 and
          np.all(np.isfinite(seconds)) and np.all(seconds[1:] > seconds[:-1]) and
          np.isfinite(start), "bad time grid")
    # Check BOTH directions: no reference tick without a close sample, and no
    # extra off-picture samples between ticks (e.g. inserted pictures at 60 Hz).
    # Every tick owns [PTS, PTS + 1/30). In a doubled 60 Hz recording the
    # second copy is exactly half-way to the next tick and still belongs here.
    clock = (seconds-start)/STEP
    rounded = np.rint(clock)
    cells = np.floor(np.where(abs(clock-rounded) <= PTS_SNAP/STEP, rounded, clock))
    left = int(np.searchsorted(cells, 0))
    right = int(np.searchsorted(cells, n))
    hits = np.zeros(n, dtype=np.int32)
    highest = np.zeros(n, dtype=np.int32)
    for j, ix in enumerate(cells[left:right], left):
        i = int(ix)
        hits[i] += 1
        distance = (reference[i] ^ codes[j]).bit_count()
        highest[i] = max(highest[i], distance)
    missing = np.flatnonzero(hits == 0).tolist()
    changes = np.flatnonzero(highest > loc.BITS).tolist()
    return dict(status=CLOCK if missing else CHANGE if changes else ALIGNED,
                first_candidate_frame=left, candidate_end_exclusive=right, ticks=n,
                sampled=right-left, multiply_sampled_ticks=int(np.count_nonzero(hits > 1)),
                missing_ticks=len(missing), missing_spans=spans(missing),
                changed_ticks=len(changes), picture_spans=spans(changes),
                max_bits=int(highest.max()), max_tick=int(highest.argmax()) if highest.any() else None,
                native_hd_verified=False, same_cut_verified=False, replacement_approved=False)


def reference(x, points, db, packs):
    profile = db[x["main"]]
    check(profile["raw_sha256"] == x["raw_sha256"], "unexpected main")
    yuv, _, opaque, _ = anchor.audit.original(profile, packs)
    n = int(x["main_frames"])
    check(sha(yuv) == x["decoded_sha256"] and len(yuv) == opaque == n and
          x["native"] == "416x232" and x["fps"] == "30/1", "source changed")
    samples = yuv[:, :anchor.W*anchor.H].reshape(n, anchor.H, anchor.W)
    result = [int.from_bytes(anchor.gradient(f).tobytes(), "big") for f in samples]
    check(len(points) == 5 and all(result[int(p["local_frame"])] == int(p["source_code"], 16)
                                   for p in points), "wrong anchor")
    return result


def challenge(ref, points, seconds, observed):
    # Alter ONLY a list of fingerprints in RAM. Leave all five original anchors untouched.
    valid = {int(x["local_frame"]) for x in points}
    # Choose an interior, high-contrast one-second interval between anchor points.
    options = [(sum(z.bit_count() for z in ref[i:i+30]), i) for i in range(1, len(ref)-30)
               if not valid.intersection(range(i, i+30))]
    check(bool(options) and len(ref) == len(seconds) == len(observed), "no test window")
    _, first = max(options)
    last = first+30
    masked = list(observed)
    masked[first:last] = [0]*30
    state, match = loc.locate(points, seconds, masked)
    check(state == loc.READY and max(abs(t) for _, t, _ in match) <= loc.TOLERANCE, "control lost anchors")
    altered = coverage(ref, seconds, masked, 0.)
    check(altered["status"] == CHANGE and altered["changed_ticks"] > 0 and
          all(first <= a < b <= last for a, b in altered["picture_spans"]), "interior mismatch not detected")
    return dict(start=first, end_exclusive=last, locator=state, compare=altered)


def analyze(root, path, digest, pins, *, control=False):
    main, points = loc.baseline(root, pins)
    check(path.is_absolute() and not str(path).startswith(("//", "\\\\")) and
          not path.is_symlink() and path.is_file() and path.suffix.lower() in (".mp4", ".mkv", ".mov", ".webm")
          and not str(path.resolve()).startswith("\\\\"), "local file required")
    before = path.stat()
    check(len(digest) == 64 and all(c in "0123456789ABCDEF" for c in digest), "SHA-256 required")
    history.link(pins, path, digest)
    media, seconds = loc.inspect_local(path)
    codes = loc.codes(path, len(seconds))
    after = path.stat()
    check((before.st_size, before.st_mtime_ns, before.st_ino) == (after.st_size, after.st_mtime_ns, after.st_ino),
          "candidate changed")
    results, data = [], None
    for item in main:
        subset = [p for p in points if p["event"] == item["event"]]
        status, match = loc.locate(subset, seconds, codes)
        row = dict(event=item["event"], title=item["title"], locator=status, check=None)
        if status == loc.READY:
            if data is None:
                _, db, packs = anchor.audit.sources(root, pins)
                data = db, packs
            ref = reference(item, subset, *data)
            shift = float(np.median([t for _, t, _ in match]))
            row["start_seconds"] = round(shift, 6)
            row["check"] = coverage(ref, seconds, codes, shift)
            if control:
                a, b = int(item["review_start"]), int(item["review_end_exclusive"])
                check(row["check"]["status"] == ALIGNED and (a, b) == (row["check"]["first_candidate_frame"],
                      row["check"]["candidate_end_exclusive"]) and b-a == len(ref), "control timeline drift")
                row["fingerprints_only_challenge"] = challenge(ref, subset, seconds[a:b]-seconds[a], codes[a:b])
        elif control:
            raise ValueError("control lost chapter")
        results.append(row)
    return dict(path=str(path), sha256=digest, media=media, results=results,
                warning="Thirty-hertz interior luma diagnostic only; no chroma, sound or native-resolution proof.",
                native_hd_verified=False, same_cut_verified=False, replacement_approved=False)


def examine(root):
    pins = {}
    controls, = anchor.geo.readback(root, pins, loc.OUT, V428, ["CONTROLS.json"])
    fixture = controls["positive"]
    path = root/anchor.collection.OUT/anchor.collection.FILE
    check(str(path) == fixture["path"], "untrusted control")
    report = analyze(root, path, fixture["sha256"], pins, control=True)
    rows = report["results"]
    check(len(rows) == 10 and sum(q["check"]["ticks"] for q in rows) == 6381 and
          report["media"] == fixture["media"], "different control")
    summary = dict(checked_original_ticks=6381, chapters=len(rows),
                   max_control_bits=max(q["check"]["max_bits"] for q in rows),
                   challenged_chapters=len(rows), challenge_ticks_per_chapter=30,
                   located_despite_mask=sum(q["fingerprints_only_challenge"]["locator"] == loc.READY for q in rows),
                   flagged_by_full_grid=sum(q["fingerprints_only_challenge"]["compare"]["status"] == CHANGE
                                            for q in rows),
                   external_hd_candidates=0, native_hd_verified=0, approved=False, media_writes=0)
    out = {"INPUTS.json": history.json_bytes(pins), "SUMMARY.json": history.json_bytes(summary),
           "CONTROLS.json": history.json_bytes(report)}
    out["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(out.items())).encode()
    return out


def run(root, mode):
    artifacts, target = examine(root), root/OUT
    if mode == "save" and not target.exists():
        with TemporaryDirectory(dir=root, prefix="cut_check_") as tmp:
            stage = Path(tmp)/OUT
            stage.mkdir()
            history.save(stage, artifacts)
            check(not target.exists(), "concurrent report")
            stage.rename(target)
    if mode != "preflight":
        check(not target.is_symlink() and target.resolve(strict=True).parent == root and
              set(target.iterdir()) == {target/k for k in artifacts} and
              all(not (target/k).is_symlink() and (target/k).read_bytes() == v for k, v in artifacts.items()),
              "different evidence")
    print(artifacts["SUMMARY.json"].decode(), sha(artifacts["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify", "compare"))
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    base = args.root.resolve(strict=True)
    if args.mode == "compare":
        check(args.candidate and args.sha256, "supply local path and SHA-256")
        print(json.dumps(analyze(base, args.candidate, args.sha256.upper(), {}), ensure_ascii=False, indent=2))
    else:
        check(not args.candidate and not args.sha256, "use compare for a candidate")
        run(base, args.mode)
