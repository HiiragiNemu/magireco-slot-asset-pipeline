"""First-pass cut intervals, aliases and tail constraints; NOT a render schedule."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from .audit_ac0101_native416_evidence import check, load
from .audit_native416_audio_sources import sha
from .build_ac0005_title_audio_revision import verified
from .build_native416_authoritative_longform_review_hub import file_sha256, write_json

SHUTTERS = {"SHUTTER_WIN": (6970, 60), "SHUTTER_HATTEN": (6974, 480),
            "SHUTTER_CZ": (6975, 480), "SHUTTER_ZENCHOU": (6972, 480)}


def intervals(host, layer):
    start, stop, *other = host["motion_key"]
    check(other == [start, stop, start, stop, -1] and start == host["parent_start_frame"]
          and start >= 0 and stop >= start, "unresolved parent remap")
    check(layer["host"] == host["host"] and layer["frame_count"] > 0
          and layer["end_inclusive"]+1 == layer["start"]+layer["frame_count"]
          and 0 <= layer["start"] <= layer["end_inclusive"] <= stop-start, "child interval drift")
    a = start + layer["start"]
    b = min(host["cut_end_inclusive"], start + layer["end_inclusive"]) + 1
    check(a < b, "layer not present in cut")
    return a, b


def elementary(data):
    """Keep only video packets, never hand audio or USM metadata to the decoder."""
    tracks = {b"@SFV": bytearray(), b"@ALP": bytearray()}
    cursor = 0
    while cursor < len(data):
        check(len(data)-cursor >= 32, "truncated USM chunk")
        kind = data[cursor:cursor+4]
        end = cursor + 8 + int.from_bytes(data[cursor+4:cursor+8], "big")
        start = cursor + 8 + data[cursor+9]
        limit = end - int.from_bytes(data[cursor+10:cursor+12], "big")
        check(cursor + 32 <= start <= limit <= end <= len(data), "invalid USM offsets")
        if kind in tracks and data[cursor+15] == 0:
            tracks[kind].extend(data[start:limit])
        cursor = end
    check(all(stream.startswith(b"\x00\x00\x01\xb3") for stream in tracks.values()),
          "missing MPEG-1 color/alpha headers")
    return tracks


def decode(stream, fmt):
    command = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "mpegvideo", "-i", "-"]
    if fmt == "gray":
        command.extend(["-vf", "extractplanes=y"])
    return subprocess.run(command + ["-fps_mode", "passthrough", "-pix_fmt", fmt, "-f", "rawvideo", "-"],
                          input=stream, stdout=subprocess.PIPE, check=True).stdout


def appearance(layer):
    # This is a conservative equality check on *decoded input layers*.
    # An equal LP or texture alone is not an alias of the whole event.
    tracks = elementary(verified(layer).read_bytes())
    color = decode(tracks[b"@SFV"], "rgb24")
    alpha = decode(tracks[b"@ALP"], "gray")
    check(len(color) == 3*len(alpha) == layer["width"] * layer["height"] * 3 * layer["frame_count"],
          f"decoded frame mismatch: {layer['source']}")
    pixels = np.frombuffer(color, np.uint8).reshape(-1, 3).copy()
    pixels[np.frombuffer(alpha, np.uint8) == 0] = 0
    return sha(bytes.fromhex(sha(pixels)) + bytes.fromhex(sha(alpha)))


def overlap(cues):
    result = []
    for a, b in combinations([q for q in cues if q["bus"] == "VOICE"], 2):
        begin = max(a["start_sample"], b["start_sample"])
        end = min(c["start_sample"] + c["duration_samples"] for c in (a, b))
        if end > begin:
            result.append(dict(requests=[a["request"], b["request"]], start=begin, end_exclusive=end))
    return result


def group_by(items):
    result = defaultdict(list)
    for name, signature in items.items():
        result[signature].append(name)
    return [names for names in result.values() if len(names) > 1]


def audit(path):
    check(file_sha256(path) == "ABAA8220A344F9D7A41758A05A672A96FE67D01E90162C5A08A2710DAA75A3FB",
          "expected the pinned v262 cut evidence")
    d = load(path)
    motion = load(verified(d["inputs"]["motion"]))
    check(motion["no_event_playback_requested"] is True, "unexpected playback authority")
    premia = load(verified(d["inputs"]["premia"]))
    check(premia["exact_slot_binary"]["inherited_sha256"] == d["inputs"]["binary"]["sha256"]
          and premia["assertions"]["premia_add_layers_unloadable_in_exact_binary"] is True,
          "premia lookup mismatch")
    excluded = {x["source"] + ".dgm" for x in d["layers"] if "path" not in x}
    check(excluded == set(premia["movie_layer_schedule"]["unloadable_layers_excluded"]),
          "unexpected unmapped additive media")
    catalog = defaultdict(list)
    images = {}
    for layer in d["layers"]:
        if "path" not in layer:
            continue
        catalog[layer["host"]].append(layer)
        images[layer["source"]] = appearance(layer)
    check(len(images) == 59, "incomplete sources")
    roles = defaultdict(list)
    for cell in d["route_cells"]:
        roles[cell["scene_name"]].append([int(cell["row_index"]), int(cell["selector_raw"])])
    signatures, events = {}, {}
    for event, spans in d["scene_cut_lengths"].items():
        controls = [s for s in motion["events"][event]["scenes"] if not s["cuts"][0]["nodes"]]
        hosts = [h for h in d["host_instances"] if h["event"] == event and h["host"] in catalog]
        scene_set = {h["scene"] for h in hosts}
        check(len(scene_set) == 1, "needs explicit cross-scene clock")
        scene = next(iter(scene_set))
        cut = spans[scene]
        spans_out, signature = [], []
        for host in hosts:
            for layer in catalog[host["host"]]:
                a, b = intervals(host, layer)
                check(b <= cut, "layer out of parent")
                name = layer["source"]
                spans_out.append(dict(source=name, cri=layer["global_index"], start=a,
                                      stop_exclusive=b, excluded_tail_frames=layer["frame_count"]-(b-a)))
                signature.append((a, b, layer["renderer_state"], layer["width"], layer["height"], images[name]))
        check({i for s in spans_out for i in range(s["start"], s["stop_exclusive"])} == set(range(cut)),
              f"unexplained picture gap: {event}")
        if scene in SHUTTERS:
            index, n = SHUTTERS[scene]
            check([(s["cri"], s["start"], s["stop_exclusive"]) for s in spans_out]
                  == [(index, 18, n+18), (2432, 0, 30)] and cut == n+18
                  and [s["name"] for s in controls] == [event] and spans[event] == 100,
                  "shutter map drift")
        else:
            check(not controls, "unexplained empty scene")
        sounds = [c for c in d["no_bgm_cue_candidates"] if c["event"] == event]
        tail = [dict(request=c["request"], bus=c["bus"], samples_past_movie_cut=delta)
                for c in sounds if (delta := c["start_sample"]+c["duration_samples"]-cut*1600) > 0]
        events[event] = dict(route_coordinates=roles[event], movie_scene=scene, movie_cut_frames=cut,
            empty_scene_frames={s["name"]: spans[s["name"]] for s in controls},
            layers=spans_out, potential_tails=tail, potential_voice_overlaps=overlap(sounds),
            voice_stop_present=event in d["voice_stop_75_events"],
            missing_caption_requests=[c["request"] for c in sounds if c["bus"] == "VOICE"
                                      and not c.get("ja_display_candidate")])
        signatures[event] = tuple(signature)
    check(len(events) == 31 and len(roles) == 31 and sum(map(len, roles.values())) == 80,
          "event or selector count mismatch")
    check([s["excluded_tail_frames"] for e in events.values() for s in e["layers"]
           if s["excluded_tail_frames"]] == [80], "unexpected premia cutoff")
    return dict(schema="ac0101_cut_intervals_v1", status="EVIDENCE_ONLY", production_allowed=False,
                source=str(path), source_sha256=file_sha256(path),
                meaning="Authored first pass only; no inferred loop count, hold, draw order or voice interruption.",
                events=events, decoded_input_sha256=images, identical_layer_candidates=group_by(images),
                equal_input_schedule_candidates=group_by(signatures), unavailable_additive=sorted(excluded),
                reference_count=sum(len(e["layers"]) for e in events.values()),
                tail_counts=dict(Counter(t["bus"] for e in events.values() for t in e["potential_tails"])),
                playback_required=["tail stop or repeat", "same-channel overlap versus interruption",
                                   "shutter visibility after movie cut", "caption text and timing"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", type=Path, required=True)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    result = audit(args.evidence)
    if args.out:
        check(not args.out.exists(), "immutable evidence already present")
        with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".ac0101-cut-") as tmp:
            out = Path(tmp)/"CUT_COVERAGE.json"
            write_json(out, result)
            check(load(out) == result, "coverage reopen failed")
            (Path(tmp)/"SHA256SUMS.txt").write_text(f"{file_sha256(out)}  {out.name}\n", encoding="ascii")
            Path(tmp).rename(args.out)
    print("PASS_EVIDENCE_ONLY", len(result["events"]), result["reference_count"],
          result["tail_counts"], result["equal_input_schedule_candidates"])
