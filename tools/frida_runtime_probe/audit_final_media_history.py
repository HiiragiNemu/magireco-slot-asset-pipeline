"""Read-only, content-addressed QA of historical deliveries, not an approval or a render.

Run as python -m tools.frida_runtime_probe.audit_final_media_history ROOT.
The frozen cohorts deliberately do not glob anonymous intermediates or backups.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

import numpy as np

from .build_ac0005_title_audio_revision import audio, verified
from .build_native416_authoritative_longform_review_hub import file_sha256
from .rebuild_native416_sample_clock import clean, packet_metrics
from .screen_native416_bgm_residue import IDS, SEGMENT, THRESHOLD, find_references, reduce_audio

OUTPUT = "final_media_history_audit_v309_20261212"
V25 = "bilibili_upload_ready_v25_no_bgm_20260724_16families"
LONG = "manual_review_native416_authoritative_longforms"
PINS = {
    "authoritative_production_inventory_v1_20260805/FINAL_MEDIA_PATH_INDEX.csv":
        "F32E63129DBC5255D0CA50812BAFD9A47AF2BE13413A1F81FD8DEE66C92FB01C",
    "manual_review_hub_v2_flat/releases/longform_authority_corrected_v6_exhaustive416_failclosed_20260819/HUB_INDEX.csv":
        "0A364A1836B582ADE7181D81A61FA15A68E670E58A5297D0F0FEDD3ADFDB9962",
    "bilibili_human_review_upload_freeze_20260727/manifests/UPLOAD_INDEX.csv":
        "7A4CD45A8B459265E67DAF48C778BF89345A85B2A6CEB46390C2EB5AD98B90C9",
    V25 + "/audit/HUMAN_PLAYBACK_APPROVALS_ZH_20260725.json":
        "62B9E9EC7B0BC65AE3D4F23298C1A547FE5215FEDB0F473E9597C275531D514C",
    V25 + "/audit/OWNER_UPLOAD_CONFIRMATION_ZH_20260725.json":
        "3BCB8A229B81DD66A4620CC415F95C7B858A97B76A6457BF9B21D4F1CD790453",
    "native416_bgm_screen_v304_20261212/BGM_SCREEN.json":
        "29BF2FF78A3EC6391803BB13689F8611D2B79A40DE814DE9C2F13983FEDFDD04",
}
V19 = "A46762ED25127DFE9F2FC0E36FB50DB9419D950D7E9819B353D70B26FA818CF1"
VERSION = "decoded-sha256-pcm-v1"


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest().upper()


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return json.load(stream) if path.suffix == ".json" else list(csv.DictReader(stream))


def supplemental_paths(root):
    """Only delivery folders (including withdrawn copies); do not ingest build inputs."""
    roots = [root / "00_BILIBILI_统一入口"]
    roots += sorted(root.glob("manual_review_candidates_v*"))
    roots += sorted(root.glob("no_bgm_editions_v*"))
    roots += sorted(root.glob("manual_review_increment_v*"))
    for folder in roots:
        if not folder.is_dir() or re.search(r"staging|preflight|timeline_test", folder.name, re.I):
            continue
        for parent, dirs, names in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if not re.search(
                r"staging|intermediate|masters|^qa$|work|\.tmp|_rollback|preflight|\.partial|clean_visual", d, re.I))
            for name in sorted(names):
                path = Path(parent) / name
                if path.suffix.lower() == ".mp4" and not name.startswith("_debug"):
                    yield path


def supplement(root, records, pins, bind):
    early = sorted((root / "manual_review_hub_v2_flat/releases").glob(
        "native416_exhaustive_new_standard_v*/REVIEW_INDEX.csv"))
    check(len(early) == 8, "pre-longform releases changed")
    for p in early:
        pins[str(p)] = file_sha256(p)
        for row in read(p):
            x = dict(row, sha256=row["existing_source_digest"] or file_sha256(Path(row["source_path"])),
                     destination=str(p.parent / row["review_relative_path"]))
            kind = "pre_longform" if row["existing_source_digest"] else "pre_longform_rehashed"
            bind(kind, x, "source_path", "destination")
    known = {path: h for h, items in records.items() for _, _, path, _ in items}
    for path in supplemental_paths(root):
        if path in known:
            continue
        check(path.resolve(strict=True).is_relative_to(root), f"external path: {path}")
        match = re.search(r"ac\d{4}", str(path.relative_to(root)))
        edition = re.search(r"__(none|ja|zh)\.mp4$", path.name, re.I)
        x = dict(path=str(path), sha256=file_sha256(path), family=match[0] if match else "",
                 edition=edition[1].lower() if edition else "", title=path.stem)
        bind("unindexed_path", x, "path")


def sources(root):
    paths = [root / p for p in PINS]
    releases = root / LONG / "releases"
    dirs = [root / (LONG + "_v1_20260824")]
    for version in range(2, 20):
        matches = list(releases.glob(f"authority_v{version}_*"))
        check(len(matches) == 1, f"ambiguous v{version}")
        dirs.append(matches[0])
    paths += [p / "HUMAN_REVIEW_INDEX.csv" for p in dirs]
    pins = {str(p): file_sha256(p) for p in paths}
    check(all(pins[str(root / p)] == h for p, h in PINS.items()), "historical index drift")
    check(pins[str(paths[-1])] == V19, "v19 drift")
    history, hub, freeze, watched, uploaded, music, *versions = map(read, paths)
    records = defaultdict(list)

    def bind(kind, row, *fields, version=0):
        digest = row["sha256"].upper()
        check(re.fullmatch(r"[A-F0-9]{64}", digest), "bad digest")
        for field in fields:
            path = Path(row[field])
            check(path.is_absolute() and path.is_relative_to(root) and path.suffix.lower() == ".mp4"
                  and path.resolve(strict=True).is_relative_to(root.resolve()), f"outside root: {path}")
            records[digest].append((kind, version, path, row))

    for v in range(19, 0, -1):
        for item in versions[v-1]:
            bind("native", item, "review_file", "source_file", version=v)
    for item in hub:
        bind("hub", item, "source_absolute_path")
    for item in freeze:
        bind("freeze", item, "packaged_absolute_path", "source_absolute_path")
    for item in history:
        if item["path_role"] != "intermediate_inside_product_root":
            bind("inventory", item, "absolute_path")
    parts = {}
    for item in uploaded["files"]:
        check(any(all(a[k] == item[k] for k in ("part", "sha256", "filename"))
                  for a in watched["files"]), f"approval mismatch: {item['part']}")
        bind("submitted", dict(item, path=str(root / V25 / "zh" / item["filename"])), "path")
        parts[item["sha256"].upper()] = item["part"]
    submitted = {x["sha256"].upper(): x for x in hub if x["already_uploaded"] == "True"}
    extra = set(submitted) - set(parts)
    check(len(parts) == 10 and set(parts) < set(submitted) and len(extra) == 1
          and submitted[next(iter(extra))]["family"] == "ac4906", "upload/history mismatch")
    parts[next(iter(extra))] = "U145"
    check(len(records) == 620 and len(hub) == 407 and len(versions[-1]) == 79
          and sum(map(len, versions)) == 1093, "cohort drift")
    supplement(root, records, pins, bind)
    return records, parts, music["music"], pins


def fingerprint(path):
    st = path.stat()
    return (st.st_dev, st.st_ino or str(path), st.st_size, st.st_mtime_ns)


def verify_paths(records):
    seen = {}
    paths = {}
    for digest, entries in records.items():
        for _, _, path, _ in entries:
            if path not in paths:
                key = fingerprint(path)
                if key not in seen:
                    seen[key] = file_sha256(path)
                    check(key == fingerprint(path), f"changing input: {path}")
                paths[path] = seen[key]
            check(paths[path] == digest, f"SHA mismatch: {path}")
    return len(paths), len(seen)


def repeat_windows(pictures):
    """Report non-overlapping exact moving repeats, zero-based half-open frames.

    Index the first occurrence of each 30f window; suppress nested subwindows
    of a match at the same lag. Static/low-variation holds are not classified.
    """
    starts, ends, matches = {}, {}, []
    for pos in range(len(pictures) - 29):
        window = tuple(pictures[pos:pos+30])
        if len(set(window)) < 12:
            continue
        first = starts.setdefault(window, pos)
        lag = pos - first
        if lag < 30 or ends.get(lag, -1) >= pos + 30:
            continue
        n = 30
        while n < lag and pos+n < len(pictures) and pictures[first+n] == pictures[pos+n]:
            n += 1
        ends[lag] = pos+n
        matches.append([first, pos, n])
    return matches


def video_clock(stream, packets):
    pts = sorted(int(p["pts"]) for p in packets)
    tick = Fraction(stream["time_base"]) * 30
    return dict(frames=len(pts), pts_errors=sum(p*tick.numerator != i*tick.denominator
                                              for i, p in enumerate(pts)),
                duration_errors=sum(int(p["duration"])*tick.numerator != tick.denominator
                                    for p in packets))


def run(args):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
    check(not p.returncode and not p.stderr.strip(), f"{args[0]} {p.returncode}: {p.stderr[:500]}")
    return p.stdout


def inspect(path, templates):
    streams = "index,codec_type,width,height,time_base,r_frame_rate,codec_name,channels,sample_rate,nb_frames"
    info = json.loads(run(["ffprobe", "-v", "error", "-show_entries",
                           f"stream={streams}:packet=stream_index,pts,duration", "-of", "json", str(path)]))
    video, = [s for s in info["streams"] if s["codec_type"] == "video"]
    tracks = [s for s in info["streams"] if s["codec_type"] == "audio"]
    check(len(tracks) <= 1, f"unexpected audio streams: {path}")

    def packets(s):
        return [p for p in info["packets"] if p["stream_index"] == s["index"]]

    vc = video_clock(video, packets(video))
    raw = run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0:v:0",
               "-fps_mode", "passthrough", "-f", "framehash", "-hash", "sha256", "-"])
    pictures = [bytes.fromhex(line.rsplit(b",", 1)[1].decode().strip()) for line in raw.splitlines()
                if line and not line.startswith(b"#")]
    check(pictures and all(len(x) == 32 for x in pictures), f"framehash: {path}")
    result = dict(width=video["width"], height=video["height"], fps=video["r_frame_rate"],
                  codec=video["codec_name"], **vc, decoded=len(pictures),
                  declared=int(video.get("nb_frames", -1)), video_sha256=sha(b"".join(pictures)),
                  repeats=repeat_windows(pictures), distinct_pictures=len(set(pictures)),
                  audio_codec="", rate=0, channels=0, pcm_sha256="", samples=0, peak=0,
                  clock=None, references={}, screen="no_audio")
    if tracks:
        track = tracks[0]
        check(track["time_base"] == "1/48000", f"unexpected audio timebase: {path}")
        clock = packet_metrics(packets(track), vc["frames"])
        del info
        pcm = np.frombuffer(run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
                                 "-map", "0:a:0", "-ar", "48000", "-ac", "2", "-f", "f32le", "-"]),
                            dtype="<f4").reshape(-1, 2)
        peak = max(float(pcm.max()), -float(pcm.min()))
        check(np.isfinite(peak), "invalid PCM")
        result.update(audio_codec=track["codec_name"], rate=int(track["sample_rate"]),
                      channels=track["channels"], clock=clock, pcm_sha256=sha(pcm), samples=len(pcm),
                      peak=peak, screen="silent" if peak == 0 else "under_2s")
        if peak and len(pcm) >= 96000:
            result.update(screen="tested", references=find_references(reduce_audio(pcm), templates))
    return result


def cache_record(digest, data):
    blob = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return json.dumps([digest, sha((VERSION+digest+blob).encode()), blob], separators=(",", ":"))


def compute(root, out, workers):
    records, parts, music, pins = sources(root)
    counts = verify_paths(records)
    print("verified paths / physical / hashes:", *counts, len(records), flush=True)
    check(set(map(int, music)) == IDS, "reference set")
    templates = {int(sid): reduce_audio(audio(verified(ref)))[:SEGMENT].astype("<f8").tobytes()
                 for sid, ref in music.items()}
    out.mkdir(exist_ok=True)
    cache = out / "TECHNICAL.jsonl"
    results = {}
    if cache.exists():
        for line in cache.read_text(encoding="utf8").splitlines():
            digest, _, blob = json.loads(line)
            data = json.loads(blob)
            check(digest in records and digest not in results and cache_record(digest, data) == line,
                  "cache integrity error")
            results[digest] = data
    queue = list(dict.fromkeys([*parts, *records]))
    pending = [h for h in queue if h not in results]

    def process(h):
        path = records[h][0][2]
        try:
            return inspect(path, templates)
        except Exception as exc:
            print(f"failed: {path}: {exc}", flush=True)
            return None

    with cache.open("a", encoding="utf8", newline="\n") as f, ThreadPoolExecutor(workers) as pool:
        for digest, result in zip(pending, pool.map(process, pending)):
            if result is None:
                continue
            results[digest] = result
            print(cache_record(digest, result), file=f, flush=True)
            if digest in parts or len(results) % 50 == 0:
                print(len(results), parts.get(digest, ""), result["frames"],
                      {s: z["score"] for s, z in result["references"].items() if z["score"] >= THRESHOLD},
                      flush=True)
    check(results.keys() == records.keys(), "incomplete audit; inspect failures before resuming")
    return records, parts, pins, results, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    root_args = parser.parse_args()
    root = root_args.root.resolve(strict=True)
    out = root / OUTPUT
    compute(root, out, root_args.workers)


if __name__ == "__main__":
    main()
