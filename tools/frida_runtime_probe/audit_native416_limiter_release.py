"""Check the files actually linked in v21, including sample-level mix placement.

This checks the editorial timeline of the output. It does not prove host
creation, voice stops, or mouth motion in the original game.
"""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import repair_native416_limiter_clock as fix
from . import report_final_media_history as history
from .audit_final_media_history import check, file_sha256, sha
from .audit_native416_shared_endings import pinned, verify_release
from .measure_native416_overlap_audio import match_position

OUT = "native416_final_audio_recheck_v319_20261213"
INDEX = "748A23F3769B3C5F87E732861E41082DA0B10C7B9BD12E15B455BEFFC0E74F93"
PLAN = "E0A3CE5CD6AD0A9352BF03B401AF405432FECECAB082A9297176572F003EEE8A"


def measure(stem, reference, decoded, start, gain, radius=512):
    """Subtract the other source contributions, not the stem under test."""
    n = len(stem)
    check(0 < n and 0 <= start <= len(reference)-n and len(decoded) >= len(reference), "out of mix")
    check(0 < gain <= 1 and np.isfinite(stem).all(), "bad reference")
    channel = int(np.argmax(np.max(np.abs(stem), axis=0)))
    src = stem[:, channel:channel+1]
    peak = float(np.max(np.abs(src)))
    if not peak:
        return dict(peak=0, lag="", cosine="", observation="silent_source")
    # Anchor the correlation window near a real signal, not a silent intro.
    anchor = int(np.argmax(np.abs(src)))
    off = min(max(0, anchor-48000), max(0, n-150000))
    left, right = max(0, start-radius), min(len(reference), start+n+radius)
    residual = (decoded[left:right, channel:channel+1] - reference[left:right, channel:channel+1])
    t = start-left
    residual[t:t+n] += src*gain
    match = match_position(src[off:], residual, t+off, radius)
    if not match:
        return dict(peak=peak, lag="", cosine="", observation="inconclusive")
    ok = match["lag"] == 0 and match["cosine"] >= .95
    return dict(peak=peak, **match, observation="aligned" if ok else "review")


def cue_check(family, report, decoded, pins, unique):
    trace = report["mix"]
    n = fix.TARGETS[family][0]*fix.SPF
    reference = np.zeros((n, 2), "<f4")
    cache, rows = {}, []
    for c in trace["cues"]:
        path = Path(c["source"])
        history.link(pins, path, c["sha256"])
        if path not in cache:
            cache[path] = fix.source_wave(path, c["granule"])
        wave, delta = cache[path]
        check(len(wave) == c["granule"] and delta == c["decoder_delta"], "changed source decoder")
        check(unique.setdefault(c["sha256"], delta) == delta, "inconsistent Vorbis length")
        i, count = c["destination_sample"], c["samples"]
        check(0 <= i < i+count <= n and count <= len(wave), "outside scene")
        reference[i:i+count] += wave[:count]
    reference *= trace["gain"]
    check(sha(reference) == trace["pcm_sha256"] and sha(decoded) == report["audio_check"]["decoded_sha256"],
          "source or decode changed")
    for c in trace["cues"]:
        wave = cache[Path(c["source"])][0][:c["samples"]]
        onset = c["destination_sample"]
        obs = measure(wave, reference, decoded, onset, trace["gain"])
        rows.append(dict(family=family, unit=c["unit"], request=c["request"], bus=c["bus"],
                         source_sha256=c["sha256"], sample=onset, seconds=round(onset/48000, 6),
                         basis=c["basis"], samples=c["samples"], **obs))
    return rows


def run(root):
    pins, unique, tracks, cues = {}, {}, [], []
    release, index = verify_release(
        root, pins, current=fix.RELEASE, current_sha=INDEX,
        previous=fix.mix.RELEASE, previous_sha=fix.v20.INDEX,
        plan=fix.PLAN, plan_sha=PLAN, changed_families=fix.TARGETS)
    plan = fix.read_plan(fix.PLAN)
    base = root/"manual_review_native416_authoritative_longforms"
    location = base/"releases"/fix.RELEASE
    pointers = pinned(pins, location/"ONE_PER_GROUP.csv", None)
    check([p["sha256"] for p in pointers] == [r["sha256"] for r in index if r["primary_review"]],
          "primary selection drift")
    previous = 0
    for group in plan["groups"]:
        f = group["family"]
        items = [row for row in index if row["family"] == f]
        check([(x["edition"], x["sha256"]) for x in items] ==
              [(x["edition"], x["sha256"]) for x in group["media"]], "wrong editions")
        for x in items:
            path = Path(x["review_file"])
            check(path.is_relative_to(location) and path.samefile(Path(x["source_file"])), "wrong release")
        aac, = {fix.stream_sha(Path(x["review_file"]), "a:0") for x in items}
        decoded = fix.audio(Path(items[0]["review_file"]))
        n = items[0]["frame_count"]*fix.SPF
        check(n <= len(decoded) < n+1024 and np.isfinite(decoded).all(), "invalid decoded length or sample")
        peak = float(np.max(np.abs(decoded)))
        check(peak < 1, f"full scale {f}: {peak}")
        tracks.append(dict(family=f, editions=len(items), aac_sha256=aac, frames=items[0]["frame_count"],
                           presentation_samples=n, decoded_samples=len(decoded), peak=peak, excess=0))
        if f in fix.TARGETS:
            payload = pinned(pins, Path(group["evidence"]["path"]), group["evidence"]["sha256"])
            fix.validate(group, payload)
            check({c["aac_sha256"] for c in payload["checks"].values()} == {aac}, "wrong track")
            previous += payload["audio_check"]["old_decoder_excess"]
            cues.extend(cue_check(f, payload, decoded, pins, unique))
    changed = sum(x["changed"] for x in release)
    check(len({t["aac_sha256"] for t in tracks}) == len(tracks) == len(pointers) == 35
          and changed == 21 and previous == 95 and len(cues) == 320, "unexpected scope")
    summary = dict(files=len(index), tracks=len(tracks), changed=changed, same_source=len(index)-changed,
                   before_excess_seven=previous, after_excess_all=0, max_peak=max(t["peak"] for t in tracks),
                   distinct_ogg_hashes=len(unique), decoder_delta_counts=dict(Counter(unique.values())),
                   cues=len(cues), observations=dict(Counter(x["observation"] for x in cues)),
                   observation_scope="editorial mix; not game scheduling, audibility or lip sync",
                   upload_allowed=False, owner_approved=False)
    return {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(pins),
            "RELEASE.csv": history.csv_bytes(release), "TRACKS.csv": history.csv_bytes(tracks),
            "CUE_CHECK.csv": history.csv_bytes(cues)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    root = args.root.resolve(strict=True)
    data = run(root)
    print(data["SUMMARY.json"].decode())
    if args.save:
        out = root/OUT
        data["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(data.items())).encode()
        out.mkdir(exist_ok=True)
        history.save(out, data)
        print(out, file_sha256(out/"SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
