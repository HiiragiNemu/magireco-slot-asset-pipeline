"""Recover the ac7108 dispatch -> ac7109 cut alias without enabling the orphan ptnTbl_ac7109.

Read-only evidence. One authored pass per movie, no runtime-duration or language approval.
"""
from collections import Counter
import json
from pathlib import Path
import struct
from zipfile import ZipFile

import numpy as np

from . import audit_native416_overlay_channels as overlay
from . import audit_native416_scene_clocks as scenes
from . import audit_native416_secondary_audio as cli
from . import build_native416_review_coverage as coverage
from . import repair_native416_limiter_clock as fx
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

OUT = "native416_ac7108_story_alias_v338_20261213"
GROUP = "83D72733541E3F58FF48651ABC5ACDB403AF2980038DFE34C6BE9C282151B79F"
PATTERN = "F9CF4780587A9F8656AE9AC3AE17983251EDDE67A94E11BF4B9876C5906B6645"
CAPTIONS = "2760AAB1E4CC58DB5BD2130F12CCDD2B07A5D26F0084BA2C7413F0EFA63F2980"
MOTION = "A7C17D48C094B803F14DDDE3160703F6027E42AFB8076B20C5B2B608C47726FC"
HOSTS = "43237581B19B7B3EEB3895F57BED6880689AAE1CFF3994FDA2A34E4C3B1149CD"
TABLE = {
    "ac7108_001": ("o8YdP8vR", "ac7109_001", 2550, [9168, 9169, 9170, 9171, 9172, 9173]),
    "ac7108_002": ("o8Yd=TJC", "ac7109_002", 2550, [9184, 9185, 9186, 9187]),
    "ac7108_003": ("o8YdIA8J", "ac7109_003", 30, []),
}
CENSUS = "2EB091D9509FE95F464AE7EAD9E8D42D41905302A74A80081F149260222DF8E3"


def walk(nodes):
    for n in nodes:
        yield n
        yield from walk(n["children"])


def controls(root, pins, routes):
    """Independent calibration using the neighbouring 14 runtime scene instances, not ac7108."""
    ref = pinned(pins, root/"runtime_ac7101_ac7107_story_scene_motion_v76_20260817"/
                 "AC7101_AC7107_RUNTIME_SCENE_MOTION.json", MOTION)
    hosts = pinned(pins, root/scenes.OUT/"HOSTS.csv", HOSTS)
    rows = []
    for event, e in ref["events"].items():
        scene, = e["scenes"]
        cut, = scene["cuts"]
        codes = {r["code_hex"] for r in routes if r["scene_name"] == event}
        check(codes == {e["event_code"]} and scene["name"] == event == cut["cut_name"]
              and cut["instance_offset_frames"] == cut["cut_start_frame"] == 0, "runtime experiment scope")
        pending = coverage.keyed([x for x in hosts if x["event"] == event], "host")
        for node in walk(cut["nodes"]):
            if node["type"] != 20:
                continue
            host = node["name"].removesuffix(".z2d")
            item = pending.pop(host)
            motion, = [x for x in node["motions"] if x["is_z2d_motion"]]
            key, = motion["keys"]
            check(node["time_remap_pointer"] is None and item["status"] == "STRUCTURAL_KEY"
                  and key["floats"] == json.loads(item["fields"]) and key["flags"] == json.loads(item["flags"])
                  and int(item["cut_frames"]) == cut["cut_end_frame"]+1, "runtime control differs")
            rows.append(dict(event=event, host=host, start=key["floats"][0], fields=item["fields"],
                             flags=item["flags"], callbacks=item["calls"], source=item["sha256"]))
        check(not pending, "unmatched runtime host")
    check(len(ref["events"]) == 14 and len(rows) == 80 and sum(int(x["callbacks"]) for x in rows) == 55,
          "lost calibration coverage")
    return rows


def dispatch(binary, pattern, routes, events):
    check(Path(pattern["lib"]).samefile(binary), "different dispatcher")
    tables = coverage.keyed(pattern["families"], "family")
    a, b = tables["ac7108"], tables["ac7109"]
    check(a["static_dispatch_reachability"] == "active_dispatcher_static_reference"
          and b["static_dispatch_reachability"] == "orphan_exported_pattern_table_no_executable_reference"
          and "ac7108" in pattern["dispatcher"]["supported_families_from_pc_relative_pointer_references"]
          and not any(x["base_name"] == "ac7109" for x in routes), "changed dispatch classification")
    with binary.open("rb") as stream:
        stream.seek(int(a["table_file_offset"], 16))
        table = struct.unpack("<180Q", stream.read(1440))
    cells = {divmod(i, 9): n for i, n in enumerate(table) if n}
    keep = [r for r in routes if r["kind"] == "187"]
    lookup = coverage.keyed([e for e in events if e["root"] == "ac7108"], "event_key")
    check(len(keep) == len(cells) == 21 and len(lookup) == 3, "changed pattern")
    for r in keep:
        key, alias = r["code_ascii_le"], r["scene_name"]
        event = lookup[key]
        cell = cells.pop((int(r["row_index"]), int(r["selector_raw"])))
        check(r["base_name"] == "ac7108" and key == TABLE[alias][0] and event["primary_animation"] == alias
              and event["main_animations"] == alias and event["overlay_count"] == "0"
              and int(event["event_index"])+1 == int(r["event_info_index"])
              and cell == int(r["code_hex"], 16) and cell.to_bytes(8, "little") == key.encode("ascii")
              and a["structural_event_bindings"][r["code_hex"]] == alias, "wrong event or index")
    check(not cells and Counter(r["scene_name"] for r in keep)
          == dict(ac7108_001=10, ac7108_002=10, ac7108_003=1), "pattern incomplete")
    return keep, lookup


def linked(scene, cut):
    code, target, frames, _ = TABLE[scene["name"]]
    link, = scene["scene_references"]
    check(link["type3_ordinal"] == cut["type3_ordinal"] and link["target_name"] == cut["name"] == target
          and link["instance_offset_frames"] == cut["scene_start_frame"] == 0
          and link["target_frame_count"] == scene["presentation_frame_count"] == cut["frame_count"] == frames,
          "invalid cross-name binding")
    return code, frames


def picture_rows(event, cut, host, layers, header, key, frames, bindings, catalog, pins):
    check(key["fields"] == [0, frames-1]*3+[-1] and header["scene_frame_count"] == frames
          and header["scene_loop_frame"] == (1500 if frames == 2550 else 0), "unknown movie parent")
    cursor = 0
    for layer in sorted(layers, key=lambda x: x["start_frame"]):
        name = layer["movie_media_reference"].removesuffix(".dgm")
        src, meta = bindings.pop(name), catalog[name]
        resource = layer["movie_resource"]
        end = layer["end_frame_inclusive"]+1
        check(cursor == layer["start_frame"] == resource["start_frame"]
              and end == resource["end_frame_inclusive"]+1
              and end-cursor == int(src["frames"]) == int(meta["frame_count"]) == layer["frame_count"]
              and layer["position"] == [512., 288.] and layer["scale"] == [1., 1.]
              and layer["opacity"] == 1 and layer["authored_blend_enum"] == 0
              and layer["effective_renderer_state"] == 1 and resource["time_remap_frame"] == 134217727
              and [meta[k] for k in ("width", "height", "frame_rate")] == ["416", "232", "30/1"]
              and src["identity"] == meta["package"]+":"+meta["package_index"]
              and Path(src["path"]).samefile(meta["durable_media_path"])
              and json.loads(src["declared_by"]) == ["ac7108"] and json.loads(src["hosts"]) == [host]
              and json.loads(src["type3"]) == ["187:"+cut], "unbound movie or placement")
        history.link(pins, Path(src["path"]), src["mp4_sha256"])
        yield dict(event=event, cut=cut, host=host, start=cursor, end=end, name=name,
                   identity=src["identity"], source=src["path"], sha256=src["mp4_sha256"],
                   raw_sha256=src["raw_sha256"], picture_sha256=src["visual_sha256"])
        cursor = end
    check(cursor == frames, "incomplete visual timeline")


def voice_row(host, raw, key, callbacks, captions, requests, directory, pins, bindings):
    cb, text = callbacks.pop(host), captions.pop(host)
    req = scenes.cb.base.callback_id(raw, cb)
    item = requests[str(req)]
    name = cb["ogg_name"]
    low, high, *_ = key["fields"]
    check(raw.count(b"\x08reqSound\x00") == 1 and key["flags"] in ([0, 1, 0], [0, 2, 0])
          and all(cb[k] == text[k] for k in ("z2d_name", "z2d_index", "z2d_offset", "z2d_size",
                                             "sound_request_id", "sound_resource_id", "ogg_name"))
          and item["first_smz_media"] == cb["smz_media"] and item["code_name"] == cb["sound_code_name"]
          and item["duration_ms_u32"] == cb["sound_duration_ms"]
          and cb["sound_resource_id"] == item["code_name"].split("_")[0]
          and Path(name).name == name and text["display_text_lines"], "bad voice binding")
    start, end = bindings
    check(start == int(cb["z2d_offset"]) and end-start == int(cb["z2d_size"]) == len(raw), "bad Z2D span")
    path = directory/name
    data = path.read_bytes()
    history.link(pins, path, sha(data))
    samples = coverage.ogg_samples(data)
    wave, delta = fx.source_wave(path, samples)
    check(abs(samples-48*int(item["duration_ms_u32"])) <= 48 and 0 <= low <= high < 450,
          "duration or voice key mismatch")
    return dict(host=host, request=req, sound_id=int(cb["sound_resource_id"]), parent_first=low,
                parent_end=high+1, child_callback=0, predicted_sample=low*1600, samples=samples,
                path=str(path), sha256=sha(data), pcm_sha256=sha(wave), decoder_delta=delta,
                text_ja=text["display_text_lines"], code=item["code_name"]), wave


def overlap(rows, waves):
    result = []
    for a, b in zip(rows, rows[1:]):
        gap = b["predicted_sample"]-a["predicted_sample"]
        check(gap > 0, "unordered voice hosts")
        wave = waves[a["request"]]
        if gap >= len(wave):
            continue
        tail = wave[gap:].astype(np.float64)
        result.append(dict(from_request=a["request"], to_request=b["request"], samples=len(tail),
                           peak=float(np.abs(tail).max()), rms=float(np.sqrt(np.mean(tail**2))),
                           nonzero=int(np.count_nonzero(tail)), stop_proven=False))
    return result


def repeated_runs(hashes, minimum=30):
    """All maximal, byte-identical runs. No threshold trimming or destructive deduplication."""
    check(minimum >= 2, "invalid window")
    seen, hits = {}, []
    for i in range(len(hashes)-minimum+1):
        key = tuple(hashes[i:i+minimum])
        for j in seen.get(key, []):
            if j and hashes[j-1] == hashes[i-1]:
                continue
            length = minimum
            while i+length < len(hashes) and hashes[i+length] == hashes[j+length]:
                length += 1
            hits.append(dict(first=j, second=i, frames=length, distinct=len(set(hashes[i:i+length]))))
        seen.setdefault(key, []).append(i)
    return hits


def verify_planes(visuals, catalog, sources, pins):
    """Compare the actual colour frames, including repeated sequences across source joins."""
    packs = overlay.containers(pins)
    by_id = {x["identity"]: x for x in sources}
    hashes, planes = [], []
    for row in visuals:
        meta, rgb, mask = overlay.decode_picture(catalog[row["name"]], packs, by_id)
        check(meta["raw_sha256"] == row["raw_sha256"] and meta["alpha_min"] == meta["alpha_max"] == 255
              and len(mask) == row["end"]-row["start"], "unproven opacity, identity or duration")
        values = [sha(frame.tobytes()) for frame in rgb]
        planes.append(dict(**meta, distinct_rgb_frames=len(set(values)),
                           decoded_sequence_sha256=sha("".join(values).encode())))
        hashes.extend(values)
        del rgb, mask
    check(len(hashes) == 5130 and len({p["decoded_sequence_sha256"] for p in planes}) == 7, "content drift")
    repeated = [i for i in range(1, len(hashes)) if hashes[i] == hashes[i-1]]
    return planes, repeated, repeated_runs(hashes)


def audit(root):
    pins = {}
    full = root.parent/"magireco_bili_fulltest_20260603"
    directory = full/"audio_assets/audio/ogg_raw"
    refs = pinned(pins, root/"native416_review_coverage_v336_20261213/SUMMARY.json", CENSUS)["inputs"]

    def fetch(k):
        x = refs[k]
        return pinned(pins, Path(x["path"]), x["sha256"])

    direct = pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", scenes.DIRECT)
    pattern = pinned(pins, root/"ac7101_ac7110_static_pattern_authority_v101_20260823"/
                     "PATTERN_TABLE_AUTHORITY.json", PATTERN)
    binary = Path(refs["binary"]["path"])
    history.link(pins, binary, refs["binary"]["sha256"])
    _, states, _ = scenes.mv.validate_exact_binary(binary)
    routes, events = fetch("routes"), fetch("events")
    controls_found = controls(root, pins, routes)
    keep, lookup = dispatch(binary, pattern, routes, events)
    requests = coverage.keyed(fetch("requests"), "request_id")
    leaves, tracks = coverage.screen(keep, events, fetch("components"), requests, binary, directory)
    check([(t["event"], t["request"], t["sound_id"]) for t in leaves] ==
          [("ac7108_001", "10281", 41014), ("ac7108_002", "10282", 41015)], "wrong beds")
    for t in leaves:
        check(t["bus"] == "SE" and t["start_ms"] == "0" and t["disposition"] == "REQUIRES_SCHEDULE",
              "wrong bus or shifted bed")
        track = tracks[t["ogg_name"]]
        path = Path(track["path"])
        history.link(pins, path, track["sha256"])
        wave, _ = fx.source_wave(path, track["samples_48000"])
        check(len(wave) == 2403841, "unexpected bed duration")
        t.update(**track, peak_after_loop=float(np.abs(wave[2400000:]).max()),
                 tail_from_loop_samples=len(wave)-2400000, last_above_001=int(
                     np.flatnonzero(np.abs(wave).max(1) > .001)[-1]))
    result = lookup[TABLE["ac7108_003"][0]]
    controls_only = [requests[k] for k in result["sound_request_ids"].split(";")]
    check(result["audio_component_count"] == "0" and result["sound_codes"] == "257;242"
          and [x["request_id"] for x in controls_only] == ["75", "68"]
          and all(not x["first_smz_media"] and x["duration_ms_u32"] == "0" and "停止" in x["code_name"]
                  for x in controls_only), "unexpected selector 5 audio")

    def select(data, key, value):
        return coverage.keyed([x for x in data if x[key].startswith(value)], key)

    callbacks = select(pinned(pins, root/"z2d_audio_timeline_v2/z2d_sound_callbacks.csv",
                       scenes.cb.EXTRA["callbacks"]), "z2d_name", "cap7109_")
    captions = select(pinned(pins, full/"subtitle_z2d_catalog/subtitle_z2d_catalog.csv", CAPTIONS),
                      "z2d_name", "cap7109_")
    sources = pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", scenes.BINDINGS)
    catalog = select(pinned(pins, root/"native416_static_source_universe_v219r5_20260824"/
                     "ALL_COMPILED_CRI_MEDIA_PROBES.csv", scenes.CATALOG), "official_name", "ac7109_")
    bindings = coverage.keyed([x for x in sources if x["owner"] == "ac7109"], "name")
    check(len(bindings) == 7 and bindings.keys() == catalog.keys(), "incomplete source universe")
    cross = [x for x in sources if json.loads(x["declared_by"]) and x["owner"] not in json.loads(x["declared_by"])]
    check(len(cross) == 21, "cross-family source count changed")

    with ZipFile(direct["apk"]) as archive:
        data = {k: archive.read("assets/"+k+".bin") for k in direct["members"]}
    check({k: sha(b) for k, b in data.items()} == direct["members"], "game data changed")
    starts = struct.unpack("<292I", data["gdb_add"])
    group = data["gdb"][starts[187]:starts[188]]
    check(sha(group) == GROUP and scenes.cb.gd.read_scene_group_names(binary)[187] == "ac7108", "group drift")
    z = scenes.cb.z2
    stems = {x: i for i, x in enumerate(z.read_native_relative_name_table(binary, z.NAME_TABLE_OFFSET, z.NAME_COUNT))}
    records = scenes.cb.gd.parse_group_chunk(group)["records"]
    scenes_by_name = coverage.keyed([x for x in records if x["record_type"] == 2], "name")
    cuts = {x["type3_ordinal"]: x for x in records if x["record_type"] == 3}
    check(scenes_by_name.keys() == TABLE.keys() and len(cuts) == 3, "scene coverage drift")
    visuals, voices, evidence, repeats, waves, sites = [], [], [], [], {}, []
    for event in dict.fromkeys(x["scene_name"] for x in keep):
        scene = scenes_by_name[event]
        link, = scene["scene_references"]
        cut = cuts.pop(link["type3_ordinal"])
        code, frames = linked(scene, cut)
        block = group[cut["offset"]:cut["offset"]+cut["total_size"]]
        check(sha(block) == cut["sha256"], "cut changed")
        rows = []
        for host, raw, layers, header, digest, _, key, status, special in scenes.site_rows(
                block, stems, data["z2d"], data["z2d_add"], states, {}):
            check(status == "STRUCTURAL_KEY" and not special, "missing parent schedule")
            sites.append(dict(event=event, cut=cut["name"], host=host, host_sha256=digest, key=key,
                              scene_frames=header["scene_frame_count"], loop_frame=header["scene_loop_frame"]))
            if layers:
                check(b"reqSound" not in raw, "new callback inside visual host")
                visuals.extend(picture_rows(event, cut["name"], host, layers, header, key, frames,
                                            bindings, catalog, pins))
            else:
                check(stems[host] == int(callbacks[host]["z2d_index"]), "bad Z2D index")
                limits = struct.unpack_from("<II", data["z2d_add"], stems[host]*4)
                voice, wave = voice_row(host, raw, key, callbacks, captions, requests, directory, pins, limits)
                waves[voice["request"]] = wave
                rows.append(dict(event=event, cut=cut["name"], **voice))
        rows.sort(key=lambda v: v["predicted_sample"])
        check([v["request"] for v in rows] == TABLE[event][-1], "incomplete request set")
        repeats.extend(overlap(rows, waves))
        voices.extend(rows)
        evidence.append(dict(event=event, code=code, group="ac7108", scene_sha256=scene["sha256"],
                             cut=cut["name"], cut_sha256=cut["sha256"], cut_offset=hex(starts[187]+cut["offset"]),
                             instance_offset=link["instance_offset_frames"], frames=frames,
                             event_requests=lookup[code]["sound_request_ids"], child_voice_count=len(rows)))
    _, buses = coverage.read_sound_divide_values(binary, {v["sound_id"] for v in voices})
    for row in voices:
        row["bus"] = coverage.VOLUME_BUS[buses[row["sound_id"]]]
        check(row["bus"] == "VOICE", "not a dialogue cue")
    identities = Counter(r["visual_sha256"] for r in sources)
    check(not cuts and not captions and not callbacks and not bindings and len(voices) == 10 and len(sites) == 13
          and len({x["sha256"] for x in visuals}) == 7 and all(identities[x["picture_sha256"]] == 1 for x in visuals)
          and [(x["from_request"], x["to_request"], x["samples"]) for x in repeats] == [(9169, 9170, 4801)],
          "unresolved or duplicate records")
    planes, repeats_at, runs = verify_planes(visuals, catalog, sources, pins)
    summary = dict(dispatch_family="ac7108", asset_owner="ac7109", type2_scenes=3, type3_cuts=3,
                   adjacent_holds=repeats_at, identical_rgb_30frame_runs=runs,
                   distinct_visual_sources=len(visuals), structural_keys=len(sites), event_SE=len(leaves),
                   voice_count=len(voices), selector_5_control_only=[v["code_name"] for v in controls_only],
                   editorial_single_pass_frames=sum(e["frames"] for e in evidence), voice_overlap=repeats,
                   static_dispatch_reference=True, orphan_ac7109_pattern_used=False, runtime_exact=False,
                   sibling_runtime_keys=len(controls_found), sibling_voice_keys=sum(int(x["callbacks"]) for x in controls_found),
                   lanes_reviewed=0, cross_family_sources=len(cross), render_approved=False,
                   remaining=["deduplicate exact RGB repeats only after audio comparison",
                              "selector exit and loop policy", "SE and VOICE stops, including 9169 tail",
                              "subtitle translation, name and display time", "no direct ac7108 scene capture"],
                   scope="Content coverage, not a single session. Do not add another family for the orphan pattern.")
    return {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(pins),
            "SCENES.csv": history.csv_bytes(evidence), "SITES.json": history.json_bytes(sites),
            "MOVIES.csv": history.csv_bytes(visuals), "VOICES.csv": history.csv_bytes(voices),
            "PLANES.csv": history.csv_bytes(planes),
            "BEDS.csv": history.csv_bytes(leaves), "CONTROLS.csv": history.csv_bytes(controls_found),
            "CROSS_FAMILY.csv": history.csv_bytes(cross)}


if __name__ == "__main__":
    cli.run_cli(__doc__, OUT, audit)
