"""Verify non-repeating post-cut source frames, audible-range support and actual clean transition."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_collection_layers as linked
from .audit_final_media_history import check, sha

geo, fam, trim, audit, SPF = linked.geo, linked.fam, linked.trim, linked.audit, linked.SPF
OUT = "native416_tail_signal_v586_20261216"
V583 = "3AAFA58E8BA929A45534EB9CDB6457CBF37F3C1B48C22023FA96160661777C86"
EMPTY = sha(b"()")
Y = 416*232
ROCKET = "ac7210_004"


def support(wave, frames):
    check(wave.shape == (frames*SPF, 2) and len(wave) and np.isfinite(wave).all(), "bad stereo range")
    active = np.flatnonzero(wave.any(axis=1))
    return dict(signal_frames=int(len(np.unique(active//SPF))), signal_samples=len(active),
                signal_first=int(active[0]) if len(active) else None, signal_end=int(active[-1])+1 if len(active) else None,
                peak=float(np.max(np.abs(wave))), stereo_sha256=sha(wave))


def black_interval(raw, mask, output):
    """Bound a black-over model's frame mean for any opacity in the mask's range. No resize."""
    check(raw.shape == output.shape and raw.ndim == 2 and mask.ndim == 2 and len(mask) == len(raw) and
          raw.dtype == output.dtype == mask.dtype == np.uint8 and mask.shape[1] > 0, "transition input")
    shift = raw.astype(np.int16)-16
    lo = mask.min(1)/255.
    hi = mask.max(1)/255.
    positive = np.maximum(shift, 0).mean(1)
    negative = np.minimum(shift, 0).mean(1)
    minimum = 16+positive*(1-hi)+negative*(1-lo)
    maximum = 16+positive*(1-lo)+negative*(1-hi)
    observed = output.mean(1)
    check(np.all(minimum <= maximum+1e-10), "invalid luma bounds")
    return [dict(base=float(u), delivered=float(v), opacity_min=int(m.min()), opacity_max=int(m.max()),
                 black_min=float(l), black_max=float(h), clean_error=abs(float(v-u)),
                 black_error=max(0., float(v-h), float(l-v)))
            for u, v, m, l, h in zip(raw.mean(1), observed, mask, minimum, maximum, strict=True)]


def blocks(yuv):
    # Shared 192 top lines; no styled subtitle rows are compared to an uncaptioned reference.
    return yuv[:, :416*192].reshape(-1, 48, 4, 104, 4).sum(axis=(2, 4), dtype=np.int16).reshape(len(yuv), -1)


def compare(source, media):
    check(len(source) == len(media) > 1, "bad section size")
    raw, video = blocks(source), blocks(media)
    distance = audit.src.silent.distance
    error = distance(raw, video)
    step = distance(raw[1:], raw[:-1])
    margin = np.minimum(distance(video[1:], raw[:-1])-error[1:],
                        distance(video[:-1], raw[1:])-error[:-1])
    visible = step >= 1.5
    return dict(mean_block_error=float(error.mean()), peak_block_error=float(error.max()),
                strong_steps=int(visible.sum()), ambiguous_strong_steps=int((visible & (margin <= 0)).sum()),
                same_adjacent_top=int((video[1:] == video[:-1]).all(1).sum()),
                clean_top_sha256=sha(source[:, :416*192].tobytes()),
                delivered_top_sha256=sha(media[:, :416*192].tobytes()))


def check_section(segment, frames, pairs, pcm, counts):
    a, b = int(segment["first"]), int(segment["end"])
    i = int(segment["source_index"])
    check(segment["step"] == "1" and int(segment["next_index"]) == i+b-a and
          0 <= i < i+b-a <= len(pairs) and 0 <= a < b <= len(frames), "incorrect interval")
    for pos, index in enumerate(range(i, i+b-a), a):
        frame = frames[pos]
        check(frame["picture_pair"] == pairs[index] and counts[pairs[index]] == 1 and
              frame["frame"] == frame["first"] == str(pos) and frame["event"] == segment["event"] and
              frame["identity"] == segment["identity"] and frame["source_index"] == str(index) and
              frame["held"] == "False", "held, reused or misbound frame")
        samples = pcm[pos*SPF:(pos+1)*SPF]
        check(sha(samples) == frame["stereo"] and str(not samples.any()) == frame["silent"], "PCM mismatch")
    captioned = sum(x["text"] != EMPTY for x in frames[a:b])
    check(captioned == int(segment["caption"]), "caption interval drift")
    return dict(group=segment["group"], event=segment["event"], source=segment["identity"],
                source_first=i, first=a, end=b, frames=b-a, captions=captioned,
                voice_range=int(segment["voice_range"]), se_range=int(segment["se_range"]),
                **support(pcm[a*SPF:b*SPF], b-a))


def build(root):
    pins = {}
    spans, effects, summary = geo.readback(root, pins, linked.OUT, V583,
                                          ["SPANS.csv", "EFFECTS.csv", "SUMMARY.json"])
    frames, = geo.readback(root, pins, audit.OUT, linked.mapping.tails.V488, ["FRAMES.csv"])
    files, = geo.readback(root, pins, trim.exits.cycles.replay.OUT, trim.exits.cycles.V576, ["FILES.csv"])
    queue, = geo.readback(root, pins, audit.draft.hub.OUT, audit.draft.V483, ["FIRST_WATCH.csv"])
    masks, = geo.readback(root, pins, linked.title.OUT, linked.V415, ["SOURCES.csv"])
    _, db, packs = audit.src.sources(root, pins)
    effect, = [e for e in effects if e["layer"] == "BLACK_MASK"]
    mask, = [z for z in masks if z["identity"] == effect["identity"]]
    color, alpha, _, stats = linked.title.effects.planes(packs, mask, effect["source_sha256"])
    check(effect["event"] == ROCKET and effect["added_to_story"] == "False" and
          stats["sha_pairs"] == mask["sha_pairs"] and (color[:, :208*120] == 16).all() and
          alpha.shape == (30, 208*120) and not alpha[0].any() and np.all(alpha[1:].max(1) > 0),
          "changed secondary effect")
    counts = Counter(x["picture_pair"] for x in frames)
    check(len(frames) == 2974 and len(files) == 6 and len(counts) == 1562, "wrong picture population")
    ranges, checks, transitions = [], [], []
    for group in ("7", "8"):
        q, = [z for z in queue if z["group"] == group]
        _, doc = trim.sound.prior_mix(q, pins)
        pcm, chapters, journal, _ = trim.sound.reconstruct(int(group), doc["mix"], pins)
        current = [z for z in frames if z["group"] == group]
        check(len(current) == int(q["frame_count"]) == len(pcm)//SPF, "old mix clock")
        tails = [z for z in spans if z["group"] == group and z["policy"] == "SOURCE_COMPLETION"]
        refs = []
        for s in tails:
            raw, pairs, opaque, sfa = audit.src.original(db[s["identity"]], packs)
            check(len(pairs) == opaque and not sfa, "unexpected movie stream")
            result = check_section(s, current, pairs, pcm, counts)
            a, b = result["first"]*SPF, result["end"]*SPF
            hits = [z for z in journal if z["start"] < b and z["end"] > a]
            check(len(hits) == 1 and hits[0]["event"] == s["event"], "unknown stem")
            cue, = hits
            result.update(request=cue["request"], bus=cue["bus"],
                          samples_in_range=min(b, cue["end"])-max(a, cue["start"]))
            check(result["signal_samples"] <= result["samples_in_range"] and
                  result["samples_in_range"] <= SPF*(result["voice_range"]+result["se_range"]),
                  "waveform outside allocation")
            ranges.append(result)
            refs.append((result, raw[result["source_first"]:int(s["next_index"])]))
        if group == "8":
            start = summary["dark"]["old"]
            check(start == 1240 == chapters[ROCKET]["start_frame"]+100, "mask placement drift")
            base, ids, opaque, sfa = audit.src.original(db["patch:1532"], packs)
            check(len(ids) == opaque and not sfa and all(
                z["identity"] == "patch:1532" and z["event"] == ROCKET and z["text"] == EMPTY and
                z["picture_pair"] == ids[i] and int(z["source_index"]) == i
                for i, z in enumerate(current[start:start+30], 35)), "dark interval drift")
        versions = geo.keyed([z for z in files if z["group"] == group], "edition")
        check(set(versions) == {"none", "ja", "zh"}, "edition coverage")
        for edition, file in versions.items():
            path = Path(file["delivery"])
            geo.history.link(pins, path, file["sha256"])
            check(path.samefile(file["original"]) and len(current) == int(file["frames"]) and
                  file["exact_pts"] == "True", "delivery drift")
            movie = audit.src.legacy.decode(path, len(current))
            for result, raw in refs:
                score = compare(raw, movie[result["first"]:result["end"]])
                checks.append(dict(group=group, edition=edition, first=result["first"], end=result["end"],
                                   source=result["source"], media_sha256=file["sha256"], **score))
            if group == "8":
                data = black_interval(base[35:65, :Y], alpha, movie[start:start+30, :Y])
                for i, z in enumerate(data):
                    transitions.append(dict(edition=edition, frame=start+i, index=i, **z))
            del movie
    check(len(ranges) == 5 and len(checks) == 15 and len(transitions) == 90 and
          sum(z["frames"] for z in ranges) == 392 and
          all(z["ambiguous_strong_steps"] == 0 for z in checks), "post-cut coverage changed")
    scores = []
    for name in ("none", "ja", "zh"):
        active = [z for z in transitions if z["edition"] == name and z["opacity_max"]]
        check(len(active) == 29 and all(z["black_error"] > z["clean_error"] for z in active),
              "black-overlay match requires review")
        scores.append(dict(edition=name, active=len(active), avg_base_error=sum(
            z["clean_error"] for z in active)/len(active), avg_minimum_mask_error=sum(
            z["black_error"] for z in active)/len(active)))
    totals = dict(segments=len(ranges), source_only_once_in_pair=392, editions=6,
                  active_frames=sum(z["signal_frames"] for z in ranges),
                  nonzero_pairs=sum(z["signal_samples"] for z in ranges),
                  mask_test=scores, matched_all_strong_steps=True, media_changed=False,
                  render_allowed=False, human_approved=False, upload=False,
                  scope="Old masters and delivered images. Nonzero is not perceptibility. No device claim.")
    return fam.stages.policy.outputs(totals, pins, TAILS=ranges, CHECKS=checks, TRANSITION=transitions)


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
