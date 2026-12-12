"""Check the running Slot idle movie against its named game-table source.

Observation only. No input, retained capture, title manipulation, production
or assumption that the emulator's frame count is a presentation clock.
"""
import argparse
from datetime import datetime
from pathlib import Path
import struct
import subprocess
from zipfile import ZipFile

import numpy as np

from . import audit_native416_scene_clocks as census
from . import report_final_media_history as history
from . import verify_slot_adb_display as device
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned
from .build_ac0005_title_audio_revision import ff


MOVIE = "09AE383E29BDB281A27DCD6765A2E21399EE75E7636905497CC0AA61B1462946"
CUT = "83EA93CC118C294E718F4C7B1D68743E8FB6B7007C60A0FC1C1CFB121876F84D"
CROP = "crop=416:316:62:276,scale=80:64:flags=area"


def evidence(root):
    pins = {}
    refs = pinned(pins, root/census.COVER/"SUMMARY.json", census.BASE)["inputs"]

    def rows(key):
        ref = refs[key]
        return pinned(pins, Path(ref["path"]), ref["sha256"])

    event, = census.routed_events(rows("routes"), rows("events"), {"ac9901"}).values()
    check(event["event"] == "DEMO_001" and not event["secondary"] and event["routes"] == "0:0",
          "idle route mismatch")
    binary = Path(refs["binary"]["path"])
    history.link(pins, binary, refs["binary"]["sha256"])
    build, states, _ = census.mv.validate_exact_binary(binary)
    group_names = census.cb.gd.read_scene_group_names(binary)
    z2 = census.cb.z2
    names = z2.read_native_relative_name_table(binary, z2.NAME_TABLE_OFFSET, z2.NAME_COUNT)
    stems = {v: i for i, v in enumerate(names)}
    direct = pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", census.DIRECT)
    with ZipFile(direct["apk"]) as pack:
        data = {k: pack.read("assets/"+k+".bin") for k in direct["members"]}
    check({k: sha(v) for k, v in data.items()} == direct["members"], "pack mismatch")
    starts = struct.unpack("<292I", data["gdb_add"])
    gd = census.cb.gd
    indices = gd.archive_indices(group_names, gd.read_gdb_archive_names(binary), starts, data["gdb"])
    (_, role, scene, shift, cut, address, blob), = census.cut_groups(
        group_names, starts, data["gdb"], {event["event"]: event}, {"ac9901"}, [], archive_indices=indices)
    check(role == "primary" and scene == event["event"] and shift == 0 and cut["sha256"] == CUT
          and cut["frame_count"] == 5277, "unexpected DEMO_001")
    hosts, movies = [], []
    for host, _, layers, _, digest, _, key, status, _ in census.site_rows(
            blob, stems, data["z2d"], data["z2d_add"], states, {}):
        check(status == "STRUCTURAL_KEY", "unproven host")
        hosts.append(dict(host=host, hash=digest, key=key, layer_count=len(layers)))
        movies.extend((key["fields"][0], layer) for layer in layers)
    (start, layer), = movies
    check(start == layer["start_frame"] == 0 and layer["end_frame_inclusive"]+1 == cut["frame_count"]
          and layer["movie_media_reference"] == "ac9901_op.dgm", "movie timing")
    catalog = pinned(pins, root/"native416_static_source_universe_v219r5_20260824"/
                     "ALL_COMPILED_CRI_MEDIA_PROBES.csv", census.CATALOG)
    item, = [i for i in catalog if i["official_name"]+".dgm" == layer["movie_media_reference"]]
    check([item[k] for k in ("frame_count", "width", "height", "frame_rate")] ==
          ["5277", "512", "416", "30/1"], "unexpected movie")
    path = Path(item["durable_media_path"])
    history.link(pins, path, MOVIE)
    return path, dict(inputs=pins, table_event=event, hosts=hosts, cut_address=hex(address),
                      cut_sha256=CUT, build=build, members=direct["members"], original_frames=5277,
                      native_size=[512, 416], native_fps=30, media=str(path))


def norm(frames):
    # Only the centre-top region, clear of the transparent reels and UI strip.
    x = frames[:, 2:29, 2:-2].astype(np.float32).reshape(len(frames), -1)
    x -= x.mean(axis=1, keepdims=True)
    return x/np.maximum(np.linalg.norm(x, axis=1, keepdims=True), .01)


def independent_anchors(scores, clear):
    """Drop phase-ambiguous peaks; never fit a timeline by reordering frames.

    Neighbouring frames can be held for a few ticks, but a competing peak
    outside +/-3 source frames invalidates exact phase at that observation.
    """
    check(scores.ndim == 2 and len(scores) == len(clear) and scores.shape[1] >= 8,
          "unusable phase scores")
    indices = scores.argmax(axis=1)
    gaps = []
    for row, i in zip(scores, indices):
        rival = max(row[:max(0, i-3)].max(initial=-1.), row[i+4:].max(initial=-1.))
        gaps.append(float(row[i]-rival))
    stable = clear & (np.array(gaps) >= .01)
    return indices[stable], np.flatnonzero(stable).tolist(), np.round(gaps, 6).tolist()


def compare(sample, movie):
    check(len(sample) >= 5 and len(movie) > len(sample), "short capture or reference")
    a = norm(sample)
    forward = a @ norm(movie).T
    mirrored = a @ norm(movie[:, :, ::-1]).T
    peak = forward.max(axis=1)
    opposite = mirrored.max(axis=1)
    indices = forward.argmax(axis=1)
    # Repeated stills may match different copies. Require at least five
    # unambiguous moving anchors. A wrap/scene transition is inconclusive.
    clear = (peak >= .88) & (peak > opposite+.12)
    anchors, unique, gaps = independent_anchors(forward, clear)
    good = (len(anchors) >= max(5, .7*len(a)) and len(set(anchors)) >= 5
            and np.all(np.diff(indices[clear]) >= -2)
            and np.all(np.diff(anchors) >= -2) and anchors[-1]-anchors[0] >= 20)
    return dict(outcome="ORDER_AND_ORIENTATION_MATCH" if good else "INCONCLUSIVE",
                phase_unique_positions=unique, remote_peak_gaps=gaps,
                reference_frame_zero_based=indices.tolist(), forward=np.round(peak.astype(float), 5).tolist(),
                flipped=np.round(opposite.astype(float), 5).tolist(), clear_anchors=int(clear.sum()))


def observe(root):
    path, report = evidence(root)
    video = ff("-i", path, "-an", "-vf", "scale=80:64:flags=area", "-pix_fmt", "gray", "-f", "rawvideo", "-")
    frames = np.frombuffer(video, "u1").reshape(5277, 64, 80)
    state = device.state()
    start = datetime.now().astimezone().isoformat(timespec="seconds")
    capture = device.adb("exec-out", "screenrecord", "--display-id", state["physical"], "--size", "540x960",
                         "--time-limit", "3", "--output-format=h264", "-")
    check(state == device.state(), "display switched")
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "h264", "-i", "pipe:",
                          "-vf", CROP, "-pix_fmt", "gray", "-f", "rawvideo", "pipe:"], input=capture,
                         capture_output=True, check=True, timeout=15)
    check(not raw.stderr and raw.stdout, "decode failed")
    live = np.frombuffer(raw.stdout, "u1").reshape(-1, 64, 80)
    sample = live[::15]
    return dict(**report, device=state, observed=start, diagnostic_seconds=3, frames=len(live), stride=15,
                capture_sha256=sha(capture), crop=CROP, sample_sha256=[sha(x) for x in sample],
                production_allowed=False, inputs_sent=0, raw_retained=False, **compare(sample, frames),
                scope="Only visible part of idle presentation; not proof of full movie timing, audio or any route.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    if args.receipt:
        check(args.receipt.suffix == ".json" and not args.receipt.exists(), "use a new JSON receipt")
    report = observe(args.root.resolve(strict=True))
    out = history.json_bytes(report)
    if args.receipt:
        args.receipt.parent.mkdir(parents=True, exist_ok=True)
        with args.receipt.open("xb") as f:
            f.write(out)
        check(args.receipt.read_bytes() == out, "write mismatch")
    print({k: report[k] for k in ("outcome", "frames", "clear_anchors", "phase_unique_positions",
                                  "reference_frame_zero_based",
                                  "forward", "flipped")}, sha(out))


if __name__ == "__main__":
    main()
