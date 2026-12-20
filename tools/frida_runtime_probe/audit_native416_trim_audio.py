"""Check chapter trims on dry PCM, delivered AAC and fresh encode-only controls. No file edits."""
import argparse
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_review_audio_replay as audio
from . import audit_native416_route_exits as exits
from .audit_final_media_history import check, sha

geo, fam, mapping = exits.geo, exits.fam, exits.mapping
audit, sound = mapping.audit, exits.cycles.audio
SPF = mapping.SPF
OUT = "native416_trim_audio_v580_20261216"
V579 = "B539A4090960A2D27E5724C6EC260C77E435EE3267337A5B33437373F19A0E2B"
V551 = "2E9A9E810BDA1A46913E68C236EC3D470EE8D7F96741E89E60F3793076A6F451"


def samples(data):
    check(len(data) and data.ndim == 2 and data.shape[1] == 2 and np.isfinite(data).all(), "bad stereo")
    return int(np.count_nonzero(data.any(axis=1)))


def encode_and_decode(data):
    """ADTS in memory, no MP4 or scratch file. Check alignment against the real decode first."""
    ff = ["ffmpeg", "-v", "error", "-nostdin", "-xerror"]
    args = [*ff, "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "pipe:0",
            "-c:a", "aac", "-b:a", "192k", "-f", "adts", "pipe:1"]
    blob = subprocess.check_output(args, input=memoryview(data).cast("B"), timeout=90)
    result = subprocess.check_output([*ff, "-f", "aac", "-i", "pipe:0", "-f", "f32le", "-ar", "48000",
                                      "-ac", "2", "pipe:1"], input=blob, timeout=90)
    return np.frombuffer(result, "<f4").reshape(-1, 2)


def compare_end(pcm, actual, alternative):
    check(len(pcm) == len(actual) == len(alternative) and len(pcm) % SPF == 0 and not samples(pcm),
          "not a silent, whole-frame PCM trim")
    activity = actual.any(axis=1)
    count = samples(actual)
    check(int(activity[len(actual)-count:].sum()) == count, "not a contiguous end residual")
    return dict(samples=len(pcm), pcm_nonzero=0, decoded_nonzero=count, decoded_peak=float(np.abs(actual).max()),
                mute_next_nonzero=samples(alternative), pcm_sha256=sha(pcm), decoded_sha256=sha(actual),
                no_next_sha256=sha(alternative))


def check_one(item, pins, group, signed, edits, omit, table, earlier, invalid):
    report, doc = sound.prior_mix(item, pins)
    pcm, chapters, journal, _ = sound.reconstruct(group, doc["mix"], pins)
    files, decoded, _ = sound.verify_tracks(group, report, doc, item, pins, pcm)
    check(sha(pcm) == signed["pcm_sha256"] and signed["recorded"] == signed["reproduced"] and
          signed["kbps"] == "192" and all(f["aac"] == signed["recorded"] for f in files) and
          len(earlier) == len(files) == 3 and {z["sha256"] for z in earlier} == {f["sha256"] for f in files}
          and all(z["decoded"] == sha(decoded) for z in earlier), "not this mix")
    raw = encode_and_decode(pcm)
    skip = len(raw)-len(decoded)
    check(skip == 1024 and np.array_equal(raw[skip:], decoded), "AAC control failed to reproduce delivered decode")
    muted = pcm.copy()
    rows, tail_slices, compact = [], [], []
    for z in edits:
        key = z["event"]
        a, b, count = [int(z[k]) for k in ("first", "end", "removed")]
        check(chapters[key]["start_frame"] == a and chapters[key]["end_frame_exclusive"] == b and
              key == table[key]["event"] and a < b-count and sum(len(q) for q in compact) == int(z["out"])*SPF,
              "chapter mismatch")
        start, stop = (b-count)*SPF, b*SPF
        compact.append(pcm[a*SPF:start])
        if not count:
            continue
        chunk = [u for u in omit if u["event"] == key]
        check([int(u["old"]) for u in chunk] == list(range(b-count, b)) and
              all(u["silent"] == "True" and u["text"] == "False" for u in chunk), "wrong omitted frames")
        # Must be zero on every original stem, not just after mixing.
        for row in [j for j in journal if j["event"] == key and j["end"] > start]:
            cue, = [c for c in doc["mix"]["cues"] if c["unit"] == key and c["request"] == row["request"]]
            wave, _ = sound.limit.source_wave(Path(cue["source"]), cue["granule"])
            check(row["start"] <= start < row["end"] <= stop and not wave[start-row["start"]:row["samples"]].any(),
                  "active source would be removed")
        next_id = table[key]["edit_next"]
        check(chapters[next_id]["start_frame"] == b, "not this join")
        # A joint negative control: mute only the first 0.1s at these disjoint joins.
        check(stop+3*SPF < chapters[next_id]["end_frame_exclusive"]*SPF, "short next chapter")
        muted[stop:stop+3*SPF] = 0
        tail_slices.append((key, next_id, start, stop))
    rebuilt = encode_and_decode(muted)
    check(len(rebuilt) == len(raw), "different grid on control")
    for event, after, a, b in tail_slices:
        metrics = compare_end(pcm[a:b], decoded[a:b], rebuilt[skip+a:skip+b])
        rejected = sum(frame in invalid for frame in range(a//SPF, b//SPF))
        rows.append(dict(group=group, event=event, next_edit=after, first=a//SPF, stop=b//SPF,
                         frames=(b-a)//SPF, motion_conflicts=rejected, stream_copy_allowed=False, **metrics))
    trial = np.concatenate(compact)
    return rows, dict(group=group, rate=192, pcm=sha(pcm), decoded=sha(decoded), priming=skip,
                      unaltered_decode_exact=True, compact_frames=len(trial)//SPF, compact_pcm=sha(trial),
                      compact_payload=audio.payload(trial, 192), retained_aac=False)


def build(root):
    pins = {}
    ready, = geo.readback(root, pins, audit.draft.hub.OUT, audit.draft.V483, ["FIRST_WATCH.csv"])
    joined, = geo.readback(root, pins, exits.OUT, V579, ["EDITS.csv"])
    files, = geo.readback(root, pins, exits.cycles.OUT, exits.V578, ["FILES.csv"])
    conflicts, = geo.readback(root, pins, mapping.OUT, exits.cycles.replay.V575, ["CONFLICTS.csv"])
    mixes, = geo.readback(root, pins, audio.OUT, V551, ["MATCHES.csv"])
    edits, omitted, compact = geo.readback(root, pins, mapping.tails.OUT, mapping.V490,
                                           ["CHAPTERS.csv", "OMITTED.csv", "GROUPS.csv"])
    spans, records = [], []
    for g in (7, 8):
        def scoped(data):
            return [z for z in data if z["group"] == str(g)]
        item, = scoped(ready)
        signed, = scoped(mixes)
        prior, = scoped(compact)
        exclusions = {int(x["frame"]) for x in scoped(conflicts)}
        rows, result = check_one(item, pins, g, signed, scoped(edits), scoped(omitted),
                                 geo.keyed(scoped(joined), "event"), scoped(files), exclusions)
        check(result["compact_pcm"] == prior["pcm_sha256"] and result["compact_frames"] == int(prior["after"])
              and result["compact_payload"] != signed["recorded"], "compact trial not bound")
        spans.extend(rows)
        records.append(result)
    check(len(spans) == 6 and sum(z["frames"] for z in spans) == 88 and
          [z["decoded_nonzero"] for z in spans] == [192, 128, 128, 128, 128, 0] and
          all(z["mute_next_nonzero"] == 0 for z in spans) and
          sum(z["motion_conflicts"] for z in spans) == 16, "trim control changed")
    result = dict(joins=len(spans), frames=sum(z["frames"] for z in spans),
                  nonzero_after_encoding=sum(z["decoded_nonzero"] for z in spans),
                  mute_next_nonzero=sum(z["mute_next_nonzero"] for z in spans),
                  motion_conflicts=16, media_changed=False, render_allowed=False, human_approved=False, upload=False,
                  scope="Only the six old hypothetical trims. Do not cut compressed audio or infer a new cue.")
    return fam.stages.policy.outputs(result, pins, TRIMS=spans, GROUPS=records)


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
