"""Audit the sixteen historical silent collections in v483's pending scope, not new admission."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess

import numpy as np

from . import audit_ac1101_compact_edit as draft
from . import audit_native416_release_backlog as backlog
from .audit_final_media_history import check, sha

geo, fam = draft.geo, draft.fam
OUT = "native416_pending_collections_v492_20261216"
BIND = "native416_source_bindings_v308_20261212"
V308 = "A600596FF06D9633FDBC2C2D378A69D32864233DDD159AF6F80A5B622A47BF72"
MANIFESTS = "3F175EEAC5C6D20996729BBE1810573791B72D92A119CF381C54DE17216A9C0B"
FPS = 30
SCALE = 15360


def codec_prefix(raw):
    """Only permit the exact AVC parameter sets from this source, not a byte-count tolerance."""
    check(raw.count(b"avcC") == 1, "AVC config count")
    i = raw.index(b"avcC")
    n = int.from_bytes(raw[i-4:i], "big")
    block = raw[i+4:i+n-4]
    check(n == len(block)+8 and block[:2] == b"\x01M" and block[4:6] == b"\xff\xe1", "AVC config")
    cursor, prefix = 6, b""
    for kind in (7, 8):
        if kind == 8:
            check(block[cursor:cursor+1] == b"\x01", "PPS count")
            cursor += 1
        length = int.from_bytes(block[cursor:cursor+2], "big")
        cursor += 2
        unit = block[cursor:cursor+length]
        check(0 < length == len(unit) and unit[0] & 31 == kind, "bad parameter set")
        prefix += length.to_bytes(4, "big")+unit
        cursor += length
    check(cursor == len(block), "unknown AVC extension")
    return prefix


def compare_packets(src, dest, prefix):
    check(len(src) == len(dest) > 0, "packet count")
    extra = 0
    for old, new in zip(src, dest, strict=True):
        if old != new:
            check(prefix and new == prefix+old, "packet payload changed")
            extra += 1
    return extra


def probe(path, digest, packet_hash, frames, has_audio):
    raw = path.read_bytes()
    check(sha(raw) == digest, f"content drift {path}")
    query = ("stream=index,codec_type,codec_name,pix_fmt,width,height,r_frame_rate,time_base,nb_frames,"
             "channels,sample_rate:packet=pts,stream_index,size,pos")
    data = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", query,
                                               "-of", "json", str(path)]))
    video, *other = data["streams"]
    check((video["codec_name"], video["width"], video["height"], video["r_frame_rate"], video["time_base"],
           video["pix_fmt"], int(video["nb_frames"])) ==
          ("h264", 416, 232, "30/1", "1/15360", "yuv420p", frames), f"non-native video {path}")
    check(len(other) == int(has_audio) and all(t["codec_type"] == "audio" and
          (t["codec_name"], t["channels"], t["sample_rate"]) == ("alac", 2, "48000") for t in other),
          f"unexpected audio track {path}")
    seq, pts = [], []
    for z in data["packets"]:
        if z["stream_index"] == video["index"]:
            start, size = int(z["pos"]), int(z["size"])
            check(0 <= start < start+size <= len(raw), "packet bounds")
            seq.append(raw[start:start+size])
            pts.append(int(z["pts"]))
    check(len(seq) == len(set(pts)) == frames and sha(b"".join(seq)) == packet_hash, f"packet hash {path}")
    return seq, pts, codec_prefix(raw)


def embedded(path):
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
        "-map", "0:a:0", "-f", "s32le", "-c:a", "pcm_s32le", "-"])
    v = np.frombuffer(raw, "<i4").reshape(-1, 2)
    nonzero = np.flatnonzero(v.any(axis=1))
    return dict(samples=len(v), nonzero=len(nonzero), first=int(nonzero[0]) if len(nonzero) else None,
                end=int(nonzero[-1])+1 if len(nonzero) else None, sha256_s32=sha(raw),
                peak=float(np.abs(v.astype("i8")).max()/2**31), restore_allowed=False)


def match(z, database):
    # A silent colour MP4 can match different original alpha tracks.
    chosen, = [b for b in database[z["source_sha256"]] if b["name"] == z["official_name"] and
               Path(b["path"]) == Path(z["path"])]
    check(chosen["name"] == z["dgm_name"], "different named source")
    return chosen


def timestamp(ms):
    s, mm = divmod(ms, 1000)
    return f"{s//3600:02}:{s//60%60:02}:{s%60:02},{mm:03}"


def single(item):
    prior, report, db = item
    pins = {}
    output, labels = Path(report["output"]), Path(report["labels"])
    key = report["collection"]
    check(output == Path(prior["canonical_for_audit"]) and output.parent.name == key and
          labels.parent == output.parent and report["output_sha256"] == prior["sha256"]
          and report["technical_qa_status"] == report["source_rehash"]["status"] == "passed" and
          report["status"] == "review_only" and not report["errors"] and not report["release_eligible"]
          and not report["publishable"] and report["visual_only_output"] and report["direct_stream_copy"]
          and prior["screen"] == "no_audio", "unverified or audible collection")
    geo.history.link(pins, labels, report["labels_sha256"])
    entries = labels.read_text("utf-8-sig").strip().split("\n\n")
    frames = int(prior["frames"])
    dest, ticks, config = probe(output, prior["sha256"], report["output_video_packet_sha256"], frames, False)
    pins[str(output)] = prior["sha256"]
    check(len(entries) == report["clip_count"] == len(report["sources"]), "label count")
    decoded = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(output),
        "-map", "0:v:0", "-fps_mode", "passthrough", "-f", "framehash", "-hash", "sha256", "-"])
    pics = [bytes.fromhex(line.rsplit(b",", 1)[1].decode().strip()) for line in decoded.splitlines()
            if line and not line.startswith(b"#")]
    check(len(pics) == frames and sha(b"".join(pics)) == prior["video_sha256"], "decoded picture sequence")
    sorted_pts = sorted(ticks)
    timing_error = max(abs(t*FPS-i*SCALE) for i, t in enumerate(sorted_pts))*1000/(FPS*SCALE)
    check(abs(timing_error-float(prior["video_timing_max_ms"])) < 1e-6 and timing_error < 1000/FPS,
          "unexpected presentation drift")
    clips, sounds = [], []
    start = end_ms = 0
    for order, (z, text) in enumerate(zip(report["sources"], entries, strict=True), 1):
        chosen = match(z, db)
        identity, name = chosen["identity"], chosen["name"]
        source = Path(z["path"])
        length = int(chosen["frames"])
        end = start+length
        check(order == z["order"] and end_ms == z["start_ms"] and end_ms+z["duration_ms"] == z["end_ms"] and
              abs(z["duration_ms"]-length*1000/FPS) < 1, "non-contiguous source labels")
        end_ms = z["end_ms"]
        header, span, label = text.split("\n", 2)
        check(int(header) == order and span == timestamp(z["start_ms"])+" --> "+timestamp(end_ms)
              and label.endswith(" | "+name), "label source mismatch")
        has_audio = bool(z["source_audio_signature"]["codec_name"])
        src, pts, prefix = probe(source, chosen["mp4_sha256"], z["source_video_packet_sha256"], length, has_audio)
        pins[str(source)] = chosen["mp4_sha256"]
        check(prefix == config and sorted(ticks[start:end]) == sorted_pts[start:end] and
              sorted(range(length), key=pts.__getitem__) == sorted(range(length), key=ticks[start:end].__getitem__),
              "changed frame order or configuration")
        added = compare_packets(src, dest[start:end], prefix)
        if has_audio:
            sounds.append(dict(collection=key, identity=identity, name=name, source=str(source),
                               audio_in_output=False, **embedded(source)))
        clips.append(dict(collection=key, family=prior["family"], order=order, plan_clip=z["clip_index"],
                          owner=chosen["owner"], identity=identity, name=name, path=str(source),
                          sha256=chosen["mp4_sha256"], visual_sha256=chosen["visual_sha256"], start=start,
                          end=end, frames=length, inserted_parameter_sets=added, embedded=has_audio,
                          decoded_sequence=sha(b"".join(pics[start:end])),
                          label_end_ms=end_ms, actual_pts_end_ms=round((sorted_pts[end-1]+512)*1000/SCALE, 6)))
        start = end
    check(start == frames and bool(sounds) == report["embedded_audio_dropped"], "collection coverage")
    row = dict(collection=key, family=prior["family"], path=str(output), sha256=prior["sha256"],
               frames=frames, fps=FPS, clips=len(clips), max_pts_error_ms=round(timing_error, 6),
               prior_bucket=prior["historical_bucket"], prior_approval=prior["original_owner_receipt"],
               prior_submitted=prior["already_submitted_receipt"], technical_match=True, output_audio=False,
               new_approval=False, full_event=False)
    return pins, row, clips, sounds


def build(root):
    pins = {}
    pending, = geo.readback(root, pins, draft.hub.OUT, draft.V483, ["PENDING_SCOPE.csv"])
    scope = geo.keyed(pending, "family")
    old, = geo.readback(root, pins, "final_media_history_audit_v309_20261212", backlog.V309, ["MEDIA.csv"])
    history = sorted([z for z in old if z["family"].split("_")[0] in scope and
                      (z["width"], z["height"]) == ("416", "232")], key=lambda z: z["sha256"])
    counts = Counter(z["family"] for z in history)
    check(len(scope) == 68 and len(history) == len(geo.keyed(history, "sha256")) == 16 and
          all(counts[k] == int(z["old_silent_material_files"]) for k, z in scope.items()), "pending coverage")
    rows, = geo.readback(root, pins, BIND, V308, ["ALL_SOURCES.csv"])
    db = defaultdict(list)
    for z in rows:
        db[z["mp4_sha256"]].append(z)
    tasks, anchor = [], ""
    for x in history:
        path = Path(x["canonical_for_audit"]).with_name("material_collection_manifest.json")
        digest = geo.history.link(pins, path)
        anchor += digest+"  "+x["sha256"]+"\n"
        tasks.append((x, geo.pinned(pins, path, digest), db))
    check(sha(anchor.encode()) == MANIFESTS, "unbound collection manifests")
    output, clips, embedded_audio = [], [], []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for files, record, parts, tracks in pool.map(single, tasks):
            for source, h in files.items():
                check(pins.setdefault(source, h) == h, "source changed during run")
            output.append(record)
            clips.extend(parts)
            embedded_audio.extend(tracks)
    collisions = []
    for c in clips:
        for alias in db[c["sha256"]]:
            if alias["identity"] != c["identity"]:
                named = next(a for a in db[c["sha256"]] if a["identity"] == c["identity"])
                check(alias["color_sha256"] == named["color_sha256"] and
                      alias["alpha_sha256"] != named["alpha_sha256"], "revisit source alias")
                geo.history.link(pins, Path(alias["path"]), c["sha256"])
                collisions.append(dict(collection=c["collection"], selected=c["identity"], other=alias["identity"],
                    other_name=alias["name"], shared_mp4=c["sha256"], alpha=named["alpha_sha256"],
                    other_alpha=alias["alpha_sha256"], same_composite=False, covered_by_alias=False))
    audible = [z["identity"] for z in embedded_audio if z["nonzero"]]
    check(len(clips) == len({x["identity"] for x in clips}) == len({x["visual_sha256"] for x in clips}) == 221
          and sum(z["frames"] for z in output) == 18525 and len(collisions) == 1
          and len(embedded_audio) == 5 and audible == ["main:3170"], "revisit unique sources or embedded audio")
    summary = dict(collections=len(output), prior_families=len(counts), sources=len(clips),
                   source_families=len({z["owner"] for z in clips}), frames=sum(z["frames"] for z in output),
                   max_pts_error_ms=max(z["max_pts_error_ms"] for z in output),
                   source_audio=len(embedded_audio), nonzero=audible, alpha_conflicts=len(collisions),
                   prior_status=dict(Counter(z["prior_bucket"] for z in output)), render_allowed=False,
                   human_approved=False, upload=False,
                   scope="All v483 pending v309 416 silent hits. Packet and colour order only. "
                         "Not proof of actual layer blending, sound intent, timing or presentation order.")
    return fam.stages.policy.outputs(summary, pins, MEDIA=output, CLIPS=clips, AUDIO=embedded_audio,
                                     COLOUR_COLLISIONS=collisions)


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
