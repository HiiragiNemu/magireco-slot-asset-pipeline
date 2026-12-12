"""Reconcile complete-file uniqueness with exact repeated runs in the 416px story digests.

Read only. Compare decoded source YUV and opacity, not lossy re-encode hashes.
Audit the three v22 editions against the matched raw frames; no media trimmed.
"""
from collections import Counter
from pathlib import Path
import subprocess

import numpy as np

from . import audit_ac7108_story_alias as alias
from . import audit_native416_overlay_channels as overlay
from . import audit_native416_presentation_release as release
from . import audit_native416_scene_clocks as scenes
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

OUT = "native416_story_digest_v339_20261213"
MEDIA = "059D3BD9B42BF35C11C7777966DC5D700D63804E81AD8B2EB3DF353AF4F7C686"
LAYERS = "BBCF61D12EE815A00A8997A0CADB5E8F3EC78F1F84A31EEB7692563F41B36E2D"
ALIAS = "D69E8B5F05F95EE71DBB0D25FD025859DE399F509AD558E0300843B071A4C8ED"
BEDS = "587D61980EC1AB6760342D0441854F337B9F1E5E33EB2059729F045D0DDAA291"
VERIFICATION = "C87ABABF028D4466CB57B8759FA9288D37ED997EACD0337A0BC3506B75347A04"
FAMILIES = tuple(f"ac710{i}" for i in range(1, 9))
ED = ("none", "ja", "zh")
W, H = 416, 232
SAMPLES = 1600
SPANS = [(0, 450), (450, 1500), (1500, 2550)]
CHAPTER = 2550
FRAMES = 5130


def exact_tail(first, second):
    """Keep every different frame, even a single interruption within a similar shot."""
    check(len(first) == len(second) and len(first) > 0, "duration differs")
    changed = [i for i, (a, b) in enumerate(zip(first, second)) if a != b]
    start = changed[-1]+1 if changed else 0
    return dict(length=len(first)-start, start=start, distinct=len(set(first[start:])),
                other_equal=start-len(changed), different=len(changed))


def audio_window(samples, begin, end):
    check(0 <= begin < end <= len(samples), "audio window out of range")
    window = samples[begin:end]
    check(np.isfinite(window).all(), "invalid PCM")
    levels = np.max(np.abs(window), axis=1)
    nonzero = np.flatnonzero(levels)
    return dict(first=begin, end=end, pcm_sha256=sha(window), peak=float(levels.max()),
                rms=float(np.sqrt(np.mean(np.square(window, dtype=np.float64)))),
                last_nonzero=int(nonzero[-1])+begin if len(nonzero) else -1,
                nonzero_samples=int(len(nonzero)), above_001=int((levels > .001).sum()))


def classify(tail, first, second):
    if not tail["length"] or tail["distinct"] < 2:
        return "NO_MOVING_DUPLICATE_PROVEN"
    if first is None or second is None:
        return "SOURCE_PICTURE_ONLY"
    if first["pcm_sha256"] == second["pcm_sha256"]:
        return "MATCHED_PICTURE_AND_PCM"
    if second["nonzero_samples"] == 0:
        return "REPEATED_PICTURE_SECOND_ZERO_PCM"
    return "REPEATED_PICTURE_DISTINCT_PCM_HOLD"


def source_frames(record, packs):
    kind, index = record["identity"].split(":")
    path, offsets = packs[kind]
    a, b = overlay.media.cri.slice_bounds(offsets, int(index))
    with path.open("rb") as stream:
        stream.seek(a)
        raw = stream.read(b-a)
    check((a, b-a) == (int(record["offset"]), int(record["size"])) and sha(raw) == record["raw_sha256"],
          "changed raw media or slice")
    n = int(record["frames"])
    data = np.frombuffer(overlay.media.decode(raw, fmt="yuv420p"), "u1").reshape(n, W*H*3//2)
    alpha = np.frombuffer(overlay.media.decode(raw, "0:v:1", "yuv420p"), "u1").reshape(n, W*H*3//2)
    check(alpha[:, :W*H].min() == 255, "non-opaque source")
    keys = [sha(frame) for frame in data]
    report = dict(identity=record["identity"], name=record["name"], pack=str(path), offset=a, size=b-a,
                  raw_sha256=record["raw_sha256"], frames=n, alpha_min=255, yuv_sha256=sha(data),
                  hashes_sha256=sha("".join(keys).encode()), different_frame_hashes=len(set(keys)))
    return data[:, :W*H].reshape(n, H, W)[:, ::-1].copy(), keys, report


def stream_diff(path, expected):
    """Compare each full luma frame, capping peak RAM rather than FFmpeg worker count."""
    args = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0:v:0", "-an",
            "-vf", "extractplanes=y", "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    errors = []
    with subprocess.Popen(args, stdout=subprocess.PIPE) as proc:
        try:
            for part in expected:
                for k in range(0, len(part), 30):
                    src = part[k:k+30]
                    chunk = proc.stdout.read(src.size)
                    check(len(chunk) == src.size, "short video")
                    decoded = np.frombuffer(chunk, "u1").reshape(src.shape)
                    errors.extend(np.abs(src.astype("i2")-decoded).mean((1, 2)).tolist())
            check(not proc.stdout.read(1), "unexpected extra video frames")
        finally:
            proc.stdout.close()
        check(proc.wait() == 0, "FFmpeg failed")
    return np.array(errors)


def inputs(root, pins):
    base = root/"manual_review_native416_authoritative_longforms/releases"/release.fix.RELEASE
    index = pinned(pins, base/"HUMAN_REVIEW_INDEX.json", release.INDEX)
    media = pinned(pins, root/release.OUT/"MEDIA.csv", MEDIA)
    ready = {}
    for item, row in zip(index, media, strict=True):
        f, ed = item["family"], item["edition"]
        if f not in FAMILIES:
            continue
        path = Path(row["path"])
        check((f, ed) not in ready and f in FAMILIES[:-1] and row["family"] == f and row["edition"] == ed
              and item["sha256"] == row["current"] and item["frame_count"] == int(row["frames"]) == FRAMES
              and item["human_status"] == "HUMAN_PLAYBACK_REQUIRED" and item["audio_profile"] == "no_bgm"
              and path.samefile(item["review_file"]) and path.samefile(item["source_file"]), "review mismatch")
        history.link(pins, path, item["sha256"])
        check(release.fix.cap.stream_sha(path, "a:0") == row["aac"], "AAC changed")
        ready[f, ed] = row
    check(set(ready) == {(f, ed) for f in FAMILIES[:-1] for ed in ED}, "edition coverage")
    prod = root/"production_manifests_v76r3_ac7101_ac7107_event_global_speakers_20260817"
    verify = pinned(pins, prod/"VERIFICATION.json", VERIFICATION)
    records = {v["event"]: pinned(pins, prod/"events"/(v["event"]+".json"), v["output_sha256"])
               for v in verify["events"]}
    layers = pinned(pins, root/scenes.OUT/"LAYERS.csv", LAYERS)
    hosts = pinned(pins, root/scenes.OUT/"HOSTS.csv", alias.HOSTS)
    alias_rows = pinned(pins, root/alias.OUT/"MOVIES.csv", ALIAS)
    beds = pinned(pins, root/alias.OUT/"BEDS.csv", BEDS)
    sources = pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", scenes.BINDINGS)
    return (ready, records, layers, hosts, alias_rows, beds, alias.coverage.keyed(sources, "identity"))


def ordered_sources(f, layers, hosts, alias_rows, sources):
    if f == FAMILIES[-1]:
        rows = [dict(event=x["event"], first=x["start"], end=x["end"],
                     source=x["name"], identity=x["identity"]) for x in alias_rows]
    else:
        rows = [x for x in layers if x["family"] == f]
        check(all(x["status"] == "STRUCTURAL_KEY" and x["opacity"] == "1.0" and x["blend"] == "0"
                  and x["cut_offset"] == "0" and x["xy"] == "[512.0, 288.0]" for x in rows), "layer mismatch")
        movies = [x for x in hosts if x["family"] == f and int(x["layers"])]
        check(len(movies) == 3 and sorted(int(x["loop"]) for x in movies) == [0, 1500, 1500],
              "unexpected loop keys")
    ordered = []
    for k in (1, 2, 3):
        event = f+f"_{k:03}"
        group = sorted([x for x in rows if x["event"] == event], key=lambda x: int(x["first"]))
        intervals = [(int(x["first"]), int(x["end"])) for x in group]
        check(intervals == (SPANS if k != 3 else [(0, 30)]), "different digest schedule")
        for item, (start, end) in zip(group, intervals):
            src = sources[item["identity"]]
            check(src["name"] == item["source"] and int(src["frames"]) == end-start, "different source")
            ordered.append((event, (k-1)*CHAPTER+start, src))
    check(len(rows) == 7 and len({src["identity"] for _, _, src in ordered}) == 7, "source coverage")
    return ordered


def schedule(event, records, beds, part, pins):
    if event.startswith("ac7108"):
        bed, = [x for x in beds if x["event"] == event]
        history.link(pins, Path(bed["path"]), bed["sha256"])
        return dict(bed=bed["request"], se_end_ms=int(bed["duration_ms"]), voice_end_ms=None,
                    subtitle_end_ms=None, evidence="v338_structural_prediction_only")
    data = records[event]
    check(data["event"] == event and data["strict_no_bgm_sound_bus_contract"]["status"] == "PASS"
          and data["strict_no_bgm_sound_bus_contract"]["bgm_bus_row_count"] == 0, "bus evidence")
    for c, (_, _, src) in zip(data["clips"], part, strict=True):
        check(c["dgm_name"] == src["name"] and c["source_sha256"] == src["mp4_sha256"], "changed edit")
    bed, = [a for a in data["audio"] if a["source"] == "event_audio_component"]
    voices = [a for a in data["audio"] if a["source"] == "z2d_req_sound"]
    check(len(voices)+1 == len(data["audio"]) and bed["start_ms"] == 0
          and all(a["event_global_start_resolved"] for a in voices), "unbound audio")
    return dict(bed=bed["request_id"], se_end_ms=bed["duration_ms"],
                voice_end_ms=max(a["start_ms"]+a["duration_ms"] for a in voices),
                subtitle_end_ms=max(s["end_ms"] for s in data["subtitles"]), evidence="v76r3_parent_keys")


def audit(root):
    pins = {}
    ready, records, layers, hosts, cross, beds, sources = inputs(root, pins)
    packs = overlay.containers(pins)
    planes, windows, editions, sums, segments, global_keys = [], [], [], [], [], []
    for f in FAMILIES:
        ordered = ordered_sources(f, layers, hosts, cross, sources)
        rendered = f != FAMILIES[-1]
        if rendered:
            check(len({ready[f, e]["aac"] for e in ED}) == 1, "different audio versions")
            audio = alias.fx.audio(Path(ready[f, "none"]["path"]))
            check(0 <= len(audio)-FRAMES*SAMPLES < 1024, "audio frame count")
        parts, keys = [], []
        for event, first, src in ordered:
            y, key, info = source_frames(src, packs)
            parts.append(y)
            check(len(keys) == first, "non-contiguous placement")
            keys.extend(key)
            planes.append(dict(family=f, event=event, first=first, **info))
        check(len(keys) == FRAMES, "incomplete family")
        global_keys.extend(keys)
        family_windows = []
        for k in range(2):
            event = ordered[k*3][0]
            base = CHAPTER*k
            meta = schedule(event, records, beds, ordered[k*3:k*3+3], pins)
            a, b, end = base+450, base+1500, base+2550
            tail = exact_tail(keys[a:b], keys[b:end])
            first, second = a+tail["start"], b+tail["start"]
            check(0 < tail["length"] < 1050 and tail["distinct"] > 1, "recheck tail")
            check(meta["se_end_ms"]*30 < (second-base)*1000
                  and (not rendered or max(meta["subtitle_end_ms"], meta["voice_end_ms"])*30 < (second-base)*1000),
                  "cue in duplicate range")
            wa = wb = None
            if rendered:
                wa = audio_window(audio, first*SAMPLES, b*SAMPLES)
                wb = audio_window(audio, second*SAMPLES, end*SAMPLES)
                for role, chunk in (("original", wa), ("loop", wb)):
                    segments.append(dict(family=f, event=event, role=role, **chunk))
            info = dict(family=f, event=event, source=ordered[k*3+1][2]["identity"],
                        loop=ordered[k*3+2][2]["identity"], first=first, first_end=b, second=second,
                        second_end=end, **tail, **meta, comparison=classify(tail, wa, wb))
            family_windows.append(info)
            windows.append(info)
        if rendered:
            for edition in ED:
                item = ready[f, edition]
                errors = stream_diff(Path(item["path"]), parts)
                for w in family_windows:
                    means = {}
                    for side in ("first", "second"):
                        start, end = w[side], w[side+"_end"]
                        means[side+"_mae"] = float(errors[start:end].mean())
                        means[side+"_max_frame_mae"] = float(errors[start:end].max())
                    editions.append(dict(family=f, event=w["event"], edition=edition,
                                         path=item["path"], sha256=item["current"], aac=item["aac"], **means))
        redundant = sum(w["length"] for w in family_windows)
        sums.append(dict(family=f, existing_editions=3 if rendered else 0, authored_frames=len(keys),
                         exact_suffix_frames=redundant, remaining_frames=FRAMES-redundant,
                         counterfactual_seconds=round((FRAMES-redundant)/30, 6),
                         holds="edit boundary and continuity review; no automatic trims"))
        del parts
    runs = alias.repeated_runs(global_keys)
    check(len(planes) == 56 and len(windows) == 16 and len(editions) == 42 and len(segments) == 28,
          "incomplete scan")
    expected = {(i*FRAMES+w["first"], i*FRAMES+w["second"], w["length"])
                for i, f in enumerate(FAMILIES) for w in windows if w["family"] == f}
    for run in runs:
        run["matched_pair"] = (run["first"], run["second"], run["frames"]) in expected
    prior = [x for x in windows if x["family"] != FAMILIES[-1]]
    summary = dict(active_families=7, active_editions=21, prediction_only=["ac7108"], source_clips=len(planes),
                   source_frames=len(global_keys), distinct_whole_yuv=len({x["yuv_sha256"] for x in planes}),
                   matched_suffix_frames=sum(x["length"] for x in prior),
                   matched_in_predictions=sum(x["length"] for x in windows[len(prior):]),
                   waveforms_compared=len(segments)//2, classification=Counter(x["comparison"] for x in windows),
                   other_exact_runs_ge_30=sum(not x["matched_pair"] for x in runs),
                   max_frame_y_mae=max(x[k+"_max_frame_mae"] for x in editions for k in ["first", "second"]),
                   shorter_than_exact_proven=False, edited_media=0, approval=False,
                   scope="Raw decoded YUV420 and full opacity, [first,end) at 30 fps; AAC PCM separate. "
                         "Source equality does not imply two lossy MP4 ranges have identical packet hashes. "
                         "Perceptual similarities never determine edit points.")
    return {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(pins),
            "SOURCES.csv": history.csv_bytes(planes), "WINDOWS.csv": history.csv_bytes(windows),
            "ALL_RUNS.csv": history.csv_bytes(runs), "PCM.csv": history.csv_bytes(segments),
            "EDITION_ALIGNMENT.csv": history.csv_bytes(editions), "FAMILIES.csv": history.csv_bytes(sums)}


if __name__ == "__main__":
    alias.cli.run_cli(__doc__, OUT, audit)
