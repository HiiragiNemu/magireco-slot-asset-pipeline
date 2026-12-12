"""Join ac0101 route, layer and sound evidence. No capture, render or timing guesses."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import struct
import tempfile
from zipfile import ZipFile

from . import extract_selected_cri_usm_argb_authority as cri
from . import extract_z2d_movie_layer_blend_authority as blend
from .build_native416_authoritative_longform_review_hub import file_sha256, write_json
from .resolve_ac7206_event_audio_authority import VOLUME_BUS, read_sound_divide_values


FAMILY = "ac0101"
UNLOADABLE = {"ac8040_premia_EF_add", "ac8040_premia_EF_add_LP"}
DIGEST = "146BC4016362A3924FFF921DCF4662F282368A9FD8DD554C2343B4F67031E94C"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def keyed(records, key):
    unique = {r[key]: r for r in records}
    check(len(unique) == len(records), f"nonunique {key}")
    return unique


def paths(root):
    universe = root / "native416_static_source_universe_v219r5_20260824"
    official = root.parent / "magireco_bili_fulltest_20260603/event_timeline_official"
    parent = root / "ac0101_parent_z2d_authority_v253_20260824/NAMED_Z2D_CHUNKS.json"
    apk = Path(load(parent)["apk"]["path"])
    return {
        "parent": parent,
        "binary": Path(load(parent)["binary"]["path"]),
        "dirinfo": root / "native_dirinfo_event_tables_v255_20260824/dirinfo_event_routes.csv",
        "motion": root / "runtime_ac0101_scene_motion_v256_20260824/RUNTIME_SCENE_MOTION.json",
        "keys": root / "runtime_ac0101_sound_key_decode_v259_20260824/VERIFICATION_RECORD.json",
        "chunks": universe / "EXACT_Z2D_CHUNKS.csv",
        "catalog": universe / "ALL_COMPILED_CRI_MEDIA_PROBES.csv",
        "layers": root / "ac0101_z2d_movie_layer_authority_v254_20260824/Z2D_MOVIELAYERS.csv",
        "local": root / "ac0101_cri_argb_alpha_authority_v260_20260902/SELECTED_CRI_USM_ARGB_AUTHORITY.json",
        "shared": root / "ac0908_cri_argb_alpha_authority_v112_20260823/SELECTED_CRI_USM_ARGB_AUTHORITY.json",
        "premia": root / "ac0908_016_event_composition_authority_v115_20260823/AC0908_016_EVENT_COMPOSITION_AUTHORITY.json",
        "events": official / "event_timeline_sounds.csv",
        "components": official / "event_audio_components.csv",
        "callbacks": root / "z2d_audio_timeline_v2/z2d_sound_callbacks.csv",
        "requests": apk.parent / "asset_manifests/sound_request_struct_requests.csv",
        "captions": root / "manifests/subtitle_voice_v4/subtitle_voice_catalog.csv",
    }


def walk(nodes):
    for node in nodes:
        if node["type"] == 20:
            yield node
        yield from walk(node["children"])


def parent_key(cut, node):
    check(not cut["instance_offset_frames"] and not cut["cut_start_frame"]
          and not node["time_remap_pointer"] and len(node["motions"]) == 1,
          "offset or remapped parent needs new timing authority")
    motion = node["motions"][0]
    check(motion["is_z2d_motion"] and len(motion["keys"]) == 1, "unexpected motion form")
    key = motion["keys"][0]
    f = key["floats"]
    check(f[0] == f[2] == f[4] and int(f[0]) == f[0] and 0 <= f[0] <= cut["cut_end_frame"],
          "ambiguous Z2D instance start")
    return int(f[0]), key


def route_evidence(p):
    motion = load(p["motion"])
    events = motion["events"]
    routes = [x for x in rows(p["dirinfo"]) if x["base_name"] == FAMILY]
    check(motion["status"] == "PASSED" and len(events) == 31 and len(routes) == 80
          and Counter(x["selector_raw"] for x in routes) == {"1": 33, "2": 14, "4": 33}
          and len({(x["row_index"], x["selector_raw"]) for x in routes}) == 80
          and len({x["row_index"] for x in routes}) == 33
          and {x["scene_name"] for x in routes} == set(events), "route set drift")
    codes = {}
    for x in routes:
        event = x["scene_name"]
        code = int(x["code_hex"], 16)
        check(x["kind"] == "7" and x["route_status"] == "ok"
              and int(events[event]["event_code"], 16) == code
              and code.to_bytes(8, "little").decode("ascii") == x["code_ascii_le"],
              f"route/EventInfo/runtime disagreement: {event}")
        codes[event] = x["code_ascii_le"]
    hosts, bounds = [], {}
    for event, snapshot in events.items():
        cuts = [(s["name"], c) for s in snapshot["scenes"] for c in s["cuts"]]
        bounds[event] = {scene: cut["cut_end_frame"] + 1 for scene, cut in cuts}
        check(len(cuts) == len(bounds[event]), "nonunique scene")
        for scene, cut in cuts:
            for node in walk(cut["nodes"]):
                frame, key = parent_key(cut, node)
                hosts.append(dict(event=event, scene=scene, host=node["name"].removesuffix(".z2d"),
                                  parent_start_frame=frame, cut_end_inclusive=cut["cut_end_frame"],
                                  motion_key=key["floats"], flags=key["flags"]))
    check(len(hosts) == 66 and len({x["host"] for x in hosts}) == 50, "host set drift")
    return routes, codes, hosts, bounds


def source_bytes(p, names):
    apk = load(p["parent"])["apk"]
    with ZipFile(apk["path"]) as z:
        blob = z.read(apk["z2d_bin_entry"])
    check(hashlib.sha256(blob).hexdigest().upper() == DIGEST, "wrong Z2D package")
    index = keyed([x for x in rows(p["chunks"]) if x["z2d_name"] in names], "z2d_name")
    check(set(index) == names, "unresolved Z2D hosts")
    result = {}
    for name, row in index.items():
        start, size = int(row["chunk_offset"]), int(row["chunk_size"])
        check(row["header_status"] == "PASS" and 0 <= start < start + size <= len(blob),
              f"missing chunk: {name}")
        result[name] = blob[start:start + size]
    return result


def visuals(p, chunks):
    _, blend_table, _ = blend.validate_exact_binary(p["binary"])
    shared, local, premia = (load(p[k]) for k in ("shared", "local", "premia"))
    check(all(x["exact_slot_binary"]["inherited_sha256"] == cri.SLOT_BINARY_SHA256
              for x in (local, shared, premia)) and shared["inputs"] == local["inputs"]
          and premia["assertions"]["premia_add_layers_unloadable_in_exact_binary"] is True,
          "shared source authority differs")
    inputs = local["inputs"]
    artifacts = keyed(local["artifacts"] + shared["artifacts"], "official_name")
    catalog = keyed(rows(p["catalog"]), "official_name")
    own = {(x["z2d_name"], x["cri_lookup_base_name"], int(x["compiled_table_index"]),
            int(x["frame_count"])) for x in rows(p["layers"])}
    offsets = {pkg: cri.read_offsets(Path(inputs[pkg + "_bin"]), Path(inputs[pkg + "_add"]))
               for pkg in ("main", "patch")}
    records, used, missing = [], set(), set()
    for host, data in chunks.items():
        if host.startswith("cap"):
            continue
        layers, _ = blend.resolve_movie_layer_resources(data, blend_state_table=blend_table)
        for layer in layers:
            name = Path(layer["movie_media_reference"]).stem
            record = {"host": host, "source": name, "layer": layer["authored_reference_index"],
                      "start": layer["start_frame"], "end_inclusive": layer["end_frame_inclusive"],
                      "renderer_state": layer["effective_renderer_state"]}
            records.append(record)
            if name not in catalog:
                check(host == "ac8040_premia_EF" and name in UNLOADABLE and record["renderer_state"] == 3,
                      f"unexplained missing resource: {name}")
                missing.add(name)
                record["disposition"] = "UNLOADABLE_EXACT_NAME_NOT_IN_COMPILED_TABLE"
                continue
            src, art = catalog[name], artifacts[name]
            pkg, i = src["package"], int(src["package_index"])
            check(art["package"] == pkg and art["package_index"] == i
                  and art["global_index"] == int(src["global_index"])
                  and art["frame_count"] == layer["frame_count"], f"catalog drift: {name}")
            if host.startswith(FAMILY):
                own.remove((host, name, art["global_index"], layer["frame_count"]))
            path = Path(art["path"])
            lo, hi = cri.slice_bounds(offsets[pkg], i)
            with Path(inputs[pkg + "_bin"]).open("rb") as stream:
                stream.seek(lo)
                data_usm = stream.read(hi - lo)
            check(len(data_usm) == hi - lo == art["size"] and data_usm == path.read_bytes(),
                  f"CRI slice mismatch: {name}")
            probe = cri.validate_argb_streams(cri.ffprobe(path), name)
            check(all(art[k] == probe[k] for k in ("color_stream_index", "alpha_stream_index",
                                                   "width", "height", "frame_count", "frame_rate"))
                  and (probe["color_stream_index"], probe["alpha_stream_index"]) == (0, 1),
                  f"ARGB stream drift: {name}")
            record.update(disposition="VERIFIED_SOURCE_NOT_RENDER_PERMISSION", path=str(path),
                          sha256=hashlib.sha256(data_usm).hexdigest().upper(),
                          global_index=art["global_index"], **probe)
            used.add(name)
    check(not own and len(used) == 59 and missing == UNLOADABLE and len(records) == 61,
          "MovieLayer/binding coverage drift")
    return records


def callback_id(data, x):
    label = x["sound_code_name"].encode("utf-8")
    raw = struct.pack("<II", 0, 0xEFE58F0F) + b"\x08reqSound\x00\x01\x03" + bytes([len(label)]) + label
    check(x["function_name"] == "reqSound" and x["exec_frame"] == "0"
          and x["sound_request_match_count"] == "1"
          and data.startswith(raw, int(x["callback_offset"])) and data.count(raw) == 1,
          f"unproved callback or label: {x['z2d_name']}")
    return int(x["sound_request_id"])


def ogg_samples(raw):
    """Read page boundaries, not a byte search for a coincidental OggS in payload."""
    offset = 0
    seq = 0
    serial = None
    while offset < len(raw):
        check(len(raw) - offset >= 27 and raw[offset:offset + 5] == b"OggS\x00", "bad OGG page")
        flags, samples, stream, page = struct.unpack_from("<BQII", raw, offset + 5)
        segments = raw[offset + 26]
        start = offset + 27 + segments
        end = start + sum(raw[offset + 27:start])
        check(end <= len(raw) and page == seq and bool(flags & 4) == (end == len(raw)),
              "OGG truncated, reordered or missing EOS")
        if not seq:
            serial = stream
            check(flags & 2 and raw[start:start + 7] == b"\x01vorbis"
                  and struct.unpack_from("<I", raw, start + 12)[0] == 48000, "not 48k Vorbis")
        check(stream == serial, "multiple OGG streams")
        offset, seq = end, seq + 1
    check(seq >= 2 and 0 < samples < 2**63, "no OGG samples")
    return samples


def audio_evidence(p, chunks, codes, hosts, bounds):
    check(load(p["keys"])["checks"]["all_keys_are_generic_callSign_not_sound_callback"],
          "type82 evidence changed")
    cb = keyed([x for x in rows(p["callbacks"]) if x["z2d_name"] in chunks], "z2d_name")
    requests = keyed(rows(p["requests"]), "request_id")
    caps = keyed([x for x in rows(p["captions"]) if x["event_name"] in codes], "z2d_name")
    check(set(cb) == {n for n in chunks if n.startswith("cap")} and len(cb) == 17 and
          {n for n in cb if b"JM_" in chunks[n]} == set(caps) and len(caps) == 8,
          "voice/caption host set drift")
    sounds, leaves = ([x for x in rows(p[k]) if x["root"] == FAMILY] for k in ("events", "components"))
    check(len(sounds) == 40 and len(leaves) == 45 and
          all(codes[x["primary_animation"]] == x["event_key"] for x in sounds + leaves),
          "sound event key drift")
    parents = {(x["primary_animation"], x["request_id"], x["sound_order"]) for x in sounds}
    stops = [x["primary_animation"] for x in sounds if x["request_id"] == "75"]
    check(len(stops) == 9 and parents - {(e, "75", order) for e, req, order in parents if req == "75"}
          == {(x["primary_animation"], x["parent_request_id"], x["parent_sound_order"]) for x in leaves},
          "unmapped sound parents")
    sound_ids = {int(x["leaf_sound_code"]) for x in leaves} | {int(x["sound_resource_id"]) for x in cb.values()}
    _, buses = read_sound_divide_values(p["binary"], sound_ids)
    oggs = p["events"].parents[1] / "audio_assets/audio/ogg_raw"
    cues = []

    def add(event, request, sound, start, duration, name, **detail):
        path = oggs / name
        check(path.parent == oggs and name.startswith(f"snd_{sound:05d}_"), "wrong OGG identity")
        raw = path.read_bytes()
        samples = ogg_samples(raw)
        check(abs(samples / 48 - duration) < 1, f"OGG duration drift: {name}")
        cues.append(dict(event=event, request=request, sound_id=sound, bus=VOLUME_BUS[buses[sound]],
                         start_sample=start, duration_samples=samples, ogg=str(path),
                         sha256=hashlib.sha256(raw).hexdigest().upper(), **detail))

    for x in leaves:
        check(x["smz_matches_leaf_request"] == x["ogg_duration_match"] == "yes",
              "component SMZ/OGG mismatch")
        add(x["primary_animation"], int(x["leaf_request_id"]), int(x["leaf_sound_code"]),
            int(x["start_ms"]) * 48, int(x["duration_ms"]), x["ogg_name"],
            origin="event_component", parent_request=int(x["parent_request_id"]))
    for h in hosts:
        name, e = h["host"], h["event"]
        if name not in cb:
            continue
        x = cb[name]
        req = callback_id(chunks[name], x)
        req_row = requests[str(req)]
        check(req_row["code_name"] == x["sound_code_name"]
              and req_row["first_smz_media"] == x["smz_media"]
              and int(req_row["code_name"].split("_")[0]) == int(x["sound_resource_id"]),
              f"request/label drift: {name}")
        text = ""
        if name in caps:
            cap = caps[name]
            check(cap["event_name"] == e and cap["display_text"]
                  and (cap["sound_request_id"] or cap["previous_sound_request_id"]) == str(req),
                  "caption belongs to different request")
            text = cap["display_text"]
        add(e, req, int(x["sound_resource_id"]), h["parent_start_frame"] * 1600,
            int(x["sound_duration_ms"]), x["ogg_name"], origin="parent_z2d_key_plus_callback",
            host=name, ja_display_candidate=text, subtitle_timing_approved=False)
    check(Counter(x["bus"] for x in cues) == {"SE": 39, "BGM": 6, "VOICE": 30}
          and {x["sound_id"] for x in cues if x["bus"] == "BGM"} == {551, 552, 553},
          "no-BGM bus split drift")
    tails = {}
    for e, cuts in bounds.items():
        limit = max(cuts.values()) * 1600
        end = max(x["start_sample"] + x["duration_samples"] for x in cues
                  if x["event"] == e and x["bus"] != "BGM")
        if end > limit:
            tails[e] = {"max_loaded_cut_frames": limit // 1600, "audio_end_sample": end,
                        "overhang_samples": end - limit}
    return sorted(cues, key=lambda x: (x["event"], x["start_sample"], x["request"])), stops, tails


def audit(root):
    p = paths(root)
    bindings = {k: {"path": str(v), "sha256": file_sha256(v)} for k, v in p.items()}
    check(bindings["binary"]["sha256"] == cri.SLOT_BINARY_SHA256, "Slot binary mismatch")
    routes, codes, hosts, bounds = route_evidence(p)
    chunks = source_bytes(p, {x["host"] for x in hosts})
    layers = visuals(p, chunks)
    cues, stops, tails = audio_evidence(p, chunks, codes, hosts, bounds)
    return {
        "schema": "magireco-ac0101-evidence-join-v1", "status": "EVIDENCE_ONLY_RENDER_BLOCKED",
        "production_allowed": False, "inputs": bindings, "z2d_bin_sha256": DIGEST,
        "route_cells": routes, "scene_cut_lengths": bounds, "host_instances": hosts, "layers": layers,
        "no_bgm_cue_candidates": [c for c in cues if c["bus"] != "BGM"],
        "excluded_bgm": [c for c in cues if c["bus"] == "BGM"],
        "voice_stop_75_events": stops, "tail_screen_not_a_hold_schedule": tails,
        "remaining": ["resolve loop/hold/stop and across-cut tails before fixing durations",
                      "confirm overlay draw order, premia clip and shutter/main relationship",
                      "prove captions, dialogue transcription, translation and dedup order"],
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    result = audit(args.root)
    if args.out:
        check(not args.out.exists(), "immutable evidence already present")
        with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".ac0101-") as tmp:
            out = Path(tmp) / "AC0101_EVIDENCE.json"
            write_json(out, result)
            check(load(out) == result, "evidence reopen mismatch")
            (Path(tmp) / "SHA256SUMS.txt").write_text(f"{file_sha256(out)}  {out.name}\n", encoding="ascii")
            Path(tmp).rename(args.out)
    print("PASS_EVIDENCE_ONLY ac0101 routes=33 cells=80 events=31 USM=59 SE=39 VOICE=30 BGM_excluded=6",
          f"tail_risks={len(result['tail_screen_not_a_hold_schedule'])} production_allowed=False")
