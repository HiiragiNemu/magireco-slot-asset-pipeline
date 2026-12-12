"""Bind ac4911's distinct parent, shared, voice and layer identities, without rendering."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from itertools import combinations
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
from zipfile import ZipFile

from . import audit_native416_parent_callbacks as pc
from . import extract_z2d_movie_layer_blend_authority as mv
from .audit_ac0101_native416_evidence import check, load, rows, ogg_samples
from .audit_native416_slot_collisions import read_tables, validate_leaf
from .build_ac0005_title_audio_revision import verified
from .build_ac4001_standby_material import digest, frame_hashes
from .build_native416_authoritative_longform_review_hub import file_sha256, write_json

FAMILY = "ac4911"
INPUTS = {
    "summary": ("native416_review_coverage_v298_20261212/SUMMARY.json",
                "DB13466F92794A627C141D782B84ED5AA38ECB00E7D606D3E7150D791FC7B5ED"),
    "components": ("native416_review_coverage_v298_20261212/EVENT_COMPONENTS.csv",
                   "02577D7D3ED9ED78367D5B12B26B2611040E0214A2AE316D7112FD14F8FFDF0E"),
    "oggs": ("native416_review_coverage_v298_20261212/OGG_SOURCES.json",
             "9CF7BD8914D3D7441D6030A9D5892F0A231477B7799C563A755BD04A928DA378"),
    "direct": ("native416_direct_callbacks_v288_20261212/DIRECT.json",
               "67265A1D3E37E381C6CB8663BD75D83E633D2D3953B5E006025C9C8D17E95985"),
}
REQ_SHA = "B6270A5F65286BEE328672E6B10BE249E474DF0E4786BCE75800C387AC3BC17A"
GROUP_SHA = "790BF2784600052851F12D804A61E342FEAE540836621923F555C635455F3DB9"
STRENGTH = {"ac4911_005": "weak", "ac4911_006": "medium", "ac4911_009": "strong",
            "ac4911_010": "intense", "ac4911_011": "special"}
OUTCOMES = {"ac4911_002": "lose", "ac4911_004": "under", "ac4911_007": "large", "ac4911_008": "mokyu"}


def route_sets(cells, events):
    """Selectors may repeat a scene. They are NOT an instruction to play it twice."""
    routes = defaultdict(dict)
    for cell in cells:
        name = cell["scene_name"]
        i, selector = int(cell["row_index"]), int(cell["selector_raw"])
        check(name in events and cell["route_status"] == "ok" and selector not in routes[i]
              and cell["code_ascii_le"] == events[name]["event_key"]
              and int.from_bytes(cell["code_ascii_le"].encode("ascii"), "little") == int(cell["code_hex"], 16),
              "selector identity drift")
        routes[i][selector] = name
    check(sorted(routes) == list(range(26)) and len(cells) == 124, "incomplete selector set")
    sets = {i: set(row.values()) for i, row in routes.items()}
    plan = []
    for i, scene in sorted(sets.items()):
        opening, = scene & {"ac4911_001", "ac4911_003"}
        variant, = scene & STRENGTH.keys()
        outcome, = scene & OUTCOMES.keys()
        check(("ac4911_013" in scene) == (outcome != "ac4911_002"), "ending mismatch")
        plan.append(dict(row=i, opening=opening, strength=STRENGTH[variant], outcome=OUTCOMES[outcome],
                         cells=len(routes[i]), distinct=len(scene), membership="|".join(sorted(scene))))
    check(len({(v["opening"], v["strength"], v["outcome"]) for v in plan}) == 26 and
          sum(map(len, sets.values())) == 103, "branch evidence drift")
    # Exactly one of the five strengths occurs per row. A five-row witness proves
    # minimality for *set membership* only; it is not a recipe for a movie.
    witness = next(comb for comb in combinations(sorted(sets), len(STRENGTH))
                   if set().union(*(sets[i] for i in comb)) == set(events))
    return plan, list(witness)


def probe(row):
    path = Path(row["durable_media_path"])
    check(path.drive.upper() == "D:" and path.is_file() and path.stem == row["official_name"],
          "required durable source missing")
    raw = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
                                   "-show_entries", "stream=codec_name,width,height,r_frame_rate,nb_read_frames",
                                   "-of", "json", str(path)])
    stream, = json.loads(raw)["streams"]
    check(stream["codec_name"] == row["codec_name"] == "h264"
          and stream["r_frame_rate"] == row["frame_rate"] == "30/1"
          and all(int(row[k]) == stream[k] for k in ("width", "height"))
          and stream["nb_read_frames"] == row["frame_count"], "changed source format")
    frames = int(row["frame_count"])
    result = dict(path=str(path), sha256=file_sha256(path), probe=stream, frames=frames,
                  package=row["package"], package_index=int(row["package_index"]))
    if row["group"] == FAMILY:
        check((stream["width"], stream["height"]) == (416, 232), "not native 416")
        hashes = frame_hashes(path, frames)
        result["decoded_sequence_sha256"] = digest(b"".join(bytes.fromhex(h) for h in hashes))
    return result


def group_data(apk, members, binary):
    with ZipFile(apk) as pack:
        data = {n: pack.read("assets/"+n+".bin") for n in ("gdb", "gdb_add", "z2d", "z2d_add")}
    check({n: digest(data[n]) for n in data} == members, "different asset pack")
    names = pc.gd.read_scene_group_names(binary)
    starts = struct.unpack("<292I", data["gdb_add"])
    check(names[122] == FAMILY, "scene group drift")
    start, end = starts[122:124]
    blob = data["gdb"][start:end]
    check(digest(blob) == GROUP_SHA, "group 122 changed")
    group = pc.gd.parse_group_chunk(blob)
    z = pc.z2
    hosts = z.read_native_relative_name_table(binary, z.NAME_TABLE_OFFSET, z.NAME_COUNT)
    return data, hosts, blob, group, start


def parse_host(data, names, name, blend, blob, callbacks):
    check(names.count(name) == 1, "ambiguous host")
    index = names.index(name)
    lo, hi = struct.unpack_from("<II", data["z2d_add"], index*4)
    chunk = data["z2d"][lo:hi]
    header = mv.parse_z2d_header(chunk)
    check(header["filename"] == name+".z2d" and header["frame_rate"] == 30, "host identity drift")
    key = pc.motion_key(blob, header["filename"], header["scene_frame_count"])
    layers = [mv.parse_movie_layer(chunk, ref, blend, string_offset=off)
              for ref, off in mv.authored_movie_layer_occurrences(chunk)]
    cues = callbacks.get(name, [])
    check(len(cues) == chunk.count(b"\x08reqSound\x00") and
          sorted(int(v["callback_index"]) for v in cues) == list(range(len(cues))), "unaccounted callback")
    for cb in cues:
        check((int(cb["z2d_index"]), int(cb["z2d_offset"]), int(cb["z2d_size"])) == (index, lo, hi-lo),
              "callback offset mismatch")
        pc.base.callback_id(chunk, cb)
    return dict(host=name, index=index, sha256=digest(chunk), header=header, motion=key, layers=layers,
                has_jm=b"JM_" in chunk, requests=[int(v["sound_request_id"]) for v in cues])


def tail(start, samples, parent, child):
    """Length at 30 fps is a diagnostic only; keep integer 48 kHz sample units."""
    check(start is None or (type(start) is int and start >= 0), "negative start")
    check(samples > 0 and parent > 0 and child > 0, "missing duration")
    if start is None:
        return dict(natural_end_frames=None, beyond_parent=None, beyond_child=None)
    end = start*1600 + samples
    return dict(natural_end_frames=end/1600, beyond_parent=end > parent*1600, beyond_child=end > child*1600)


def make_cue(event, origin, parent, leaf, sid, start, ogg, commands, slots, request_names, refs):
    cmd, = commands[parent]
    channel = validate_leaf(commands, slots, parent, leaf, 0, sid)-1
    code = request_names[leaf]["code_name"]
    check(int(code.split("_")[0]) == sid and ogg.name.startswith(f"snd_{sid:05d}_"), "wrong source")
    if str(leaf) not in refs:
        samples = ogg_samples(ogg.read_bytes())
        refs[str(leaf)] = dict(path=str(ogg), sha256=file_sha256(ogg), samples=samples, code=code, sound_id=sid)
    src = refs[str(leaf)]
    check(src["path"] == str(ogg) and src["sound_id"] == sid and cmd[0] == channel, "source collision")
    return dict(event=event, origin=origin, parent=parent, request=leaf, sound_id=sid, channel=channel,
                start_frame=start, samples=src["samples"], approved=False)


def build(root):
    paths = {k: dict(path=str(root/name), sha256=h) for k, (name, h) in INPUTS.items()}
    files = {k: verified(v) for k, v in paths.items()}
    direct = load(files["direct"])
    base = load(files["summary"])["inputs"]
    paths.update({k: base[k] for k in ("events", "routes", "binary", "ac4001", "ac0101")})
    paths.update({k: direct["inputs"][k] for k in ("callbacks", "requests")})
    files.update({k: verified(v) for k, v in paths.items() if k not in files})
    shared = load(files["ac4001"])["inputs"]
    paths.update({k: shared[k] for k in ("catalog", "edges", "subtitle_event_timeline", "subtitle_z2d_catalog")})
    paths["captions"] = load(files["ac0101"])["inputs"]["captions"]
    paths["reqdata"] = dict(path=str(files["requests"].with_name("sound_request_struct_reqdata.csv")), sha256=REQ_SHA)
    files.update({k: verified(v) for k, v in paths.items() if k not in files})
    binary, apk = files["binary"], Path(direct["apk"])
    data, names, blob, group, addr = group_data(apk, direct["members"], binary)
    _, blend, _ = mv.validate_exact_binary(binary)
    events = {q["primary_animation"]: q for q in rows(files["events"]) if q["root"] == FAMILY}
    cells = [q for q in rows(files["routes"]) if q["kind"] == "122"]
    check(len(events) == 13 and len({v["event_key"] for v in events.values()}) == 13, "event drift")
    routes, witness = route_sets(cells, events)
    presentations = {v["name"]: v for v in group["type2_presentations"]}
    cuts = {v["type3_ordinal"]: v for v in group["type3_records"]}
    catalog = {v["official_name"]: v for v in rows(files["catalog"])}
    edges = {(v["z2d_name"], v["dgm_name"]) for v in rows(files["edges"])}
    callbacks = defaultdict(list)
    for v in rows(files["callbacks"]):
        callbacks[v["z2d_name"]].append(v)
    request_names = {int(v["request_id"]): v for v in rows(files["requests"])}
    slots, commands, _ = read_tables(apk, files["reqdata"])
    oggs = load(files["oggs"])
    ogg_root, = {Path(v["path"]).parent for v in oggs.values()}
    components = [v for v in rows(files["components"]) if v["family"] == FAMILY]
    direct_index = {(v["event"], v["host"], int(v["request"])): v for v in direct["callbacks"]
                    if v["family"] == FAMILY}
    videos, sources, scenes, cues, controls = {}, {}, {}, [], []
    for event, src in sorted(events.items()):
        scene = dict(event_key=src["event_key"], marker=src["markers"], presentations=[],
                     empty_route_hint=all(not v["resolved_events"] for v in cells if v["scene_name"] == event))
        scenes[event] = scene
        for item in src["main_animations"].split(";"):
            ref, = presentations[item]["scene_references"]
            rec = cuts[ref["type3_ordinal"]]
            offset = ref["instance_offset_frames"]
            direct_link = item == event
            if direct_link:
                check(ref["target_name"] == event and offset == 0, "different primary parent")
                scene["parent_frames"] = rec["frame_count"]
            check(rec["scene_start_frame"] == 0, "different type3 origin")
            cut = blob[rec["offset"]:rec["offset"]+rec["total_size"]]
            node = dict(name=item, cut=rec["name"], offset=offset, frames=rec["frame_count"],
                        address=hex(addr+rec["offset"]), sha256=digest(cut), hosts=[])
            scene["presentations"].append(node)
            if item == "uwanose":
                node["digit_nodes"] = [s.decode() for s in re.findall(
                    rb"(ac8050_(?:null_uwa_suji_keta|tx_count_uwa_suji_[0-9]{4}))\x00", cut)]
                check(len(node["digit_nodes"]) == 5, "unresolved numeric nodes changed")
            for name in re.findall(rb"([A-Za-z0-9_]+)\.z2d\x00", cut):
                host = name.decode()
                info = parse_host(data, names, host, blend, cut, callbacks)
                node["hosts"].append(info)
                for layer in info["layers"]:
                    movie = layer["z2d_reference"].removesuffix(".dgm")
                    check((host, movie) in edges, "missing compiled edge")
                    if movie not in videos:
                        videos[movie] = probe(catalog[movie])
                    check(videos[movie]["frames"] == layer["frame_count"], f"layer/source mismatch {movie}")
                for cb in callbacks.get(host, []):
                    leaf, sid = int(cb["sound_request_id"]), int(cb["sound_resource_id"])
                    check(request_names[leaf]["first_smz_media"] == cb["smz_media"]
                          and request_names[leaf]["code_name"] == cb["sound_code_name"], "sound identity drift")
                    key = info["motion"]
                    frame = None if key is None else offset + key["fields"][0]
                    if direct_link:
                        known = direct_index.pop((event, host, leaf))
                        check(known["type3_sha256"] == node["sha256"] and known["motion"] == key
                              and direct["chunks"][host]["sha256"] == info["sha256"], "direct cue mismatch")
                    cue = make_cue(event, "DIRECT" if direct_link else "SHARED", leaf, leaf, sid, frame,
                                   ogg_root/cb["ogg_name"], commands, slots, request_names, sources)
                    cue.update(host=host, callback_offset=int(cb["callback_offset"]))
                    if direct_link:
                        check(direct["sources"][str(leaf)]["sha256"] == sources[str(leaf)]["sha256"],
                              "wrong direct audio")
                    cues.append(cue)
        check("parent_frames" in scene, "missing primary cut")
        owned = {h["host"]: h for n in scene["presentations"] for h in n["hosts"]
                 if h["host"].startswith(FAMILY+"_") and h["layers"]}
        scene["family_hosts"] = sorted(owned)
        if event in STRENGTH:
            h, = owned.values()
            scene["strength"] = STRENGTH[event]
            scene["child_frames"] = h["header"]["scene_frame_count"]
            scene["loop_frame"] = h["header"]["scene_loop_frame"]
            voice, = [v for v in cues if v["event"] == event and v["origin"] == "DIRECT"]
            scene["speech"] = tail(voice["start_frame"], voice["samples"], scene["parent_frames"],
                                   scene["child_frames"])
        parents = [int(i) for i in src["sound_request_ids"].split(";") if i]
        for parent in parents:
            op, = commands[parent]
            if op[2] == 0x40000002:
                check(parent in (75, 77) and op[3] == 0 and op[21] == 0xffffffff, "unknown stop")
                controls.append(dict(event=event, request=parent, mask=hex(op[0]),
                                     channels=[k for k in range(32) if op[0] & (1 << k)]))
                continue
            row, = [v for v in components if v["event_key"] == src["event_key"]
                    and int(v["parent_request"]) == parent]
            check(row["bus"] == "SE" and row["start_ms"] == "0", "unmodeled parent sound")
            leaf = int(row["request"])
            cues.append(make_cue(event, "EVENT", parent, leaf, int(row["sound_id"]), 0,
                                  verified(oggs[row["ogg_name"]]), commands, slots, request_names, sources))
    check(not direct_index and len(components) == 12, "incomplete sound coverage")
    build_id, buses = pc.read_sound_divide_values(binary, {q["sound_id"] for q in cues})
    for q in cues:
        q["bus"] = pc.VOLUME_BUS[buses[q["sound_id"]]]
    check(Counter((q["origin"], q["bus"]) for q in cues) ==
          {("EVENT", "SE"): 12, ("SHARED", "SE"): 7, ("SHARED", "VOICE"): 1, ("DIRECT", "VOICE"): 11},
          "unexpected bus or missing shared callback")
    check(len(sources) == 22 and [q["event"] for q in cues if q["start_frame"] is None] == ["ac4911_003"],
          "unexpected unresolved timing")
    family_media = [v for v in videos.values() if "decoded_sequence_sha256" in v]
    check(len(family_media) == len({v["decoded_sequence_sha256"] for v in family_media}) == 17
          and sum(v["frames"] for v in family_media) == 1351, "wrong family media denominator")
    missing_text = [q for q in rows(files["subtitle_event_timeline"]) if q["event_name"] in events]
    mokyu, = [q for q in rows(files["subtitle_z2d_catalog"]) if q["z2d_name"] == "ac8002_chance_btn_mokyu"]
    check(len(missing_text) == 11 and not any(q["display_text"] for q in missing_text)
          and not any(q["event_name"] in events for q in rows(files["captions"]))
          and mokyu["glyph_dependency_count"] == "0", "caption source changed; re-audit")
    check(sum(v["empty_route_hint"] for v in scenes.values()) == 5
          and {k for k, v in scenes.items() if not v["family_hosts"]} == {"ac4911_003", "ac4911_012"},
          "changed visual scope")
    return dict(schema="ac4911_evidence_v1", inputs=paths, apk=str(apk), members=direct["members"],
                binary_build_id=build_id, group_offset=hex(addr), group_bytes=len(blob), group_sha256=digest(blob),
                routes=routes, selectors=cells, set_cover_only=witness, scenes=scenes, sources=sources,
                videos=videos, cues=cues, controls=controls, render_permission=False, upload_permission=False,
                blockers=["selector membership does not establish order or cuts", "003/2760 has no inline key",
                          "speech exceeds parent; prove holds, loops, exits and stop masks",
                          "shared button/transition transforms and numeric overlay unresolved",
                          "verify eight independent voice transcriptions; no approved captions"])


def publish(report, out):
    check(not out.exists(), "preserve immutable report")
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".ac4911-") as temp:
        path = Path(temp)
        write_json(path/"CLOSURE.json", report)
        check(load(path/"CLOSURE.json") == report, "JSON drift")
        for filename, records in (("ROUTES.csv", report["routes"]), ("CUES.csv", report["cues"])):
            with (path/filename).open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(k for row in records for k in row)))
                writer.writeheader()
                writer.writerows(records)
            check(len(rows(path/filename)) == len(records), "CSV drift")
        sums = "".join(f"{file_sha256(p)}  {p.name}\n" for p in sorted(path.iterdir()))
        (path/"SHA256SUMS.txt").write_text(sums, encoding="ascii")
        path.rename(out)
    print(sums)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = build(args.root)
    print("AC4911", len(report["routes"]), "rows;", len(report["videos"]), "video inputs;",
          len(report["cues"]), "potential cues;", len(report["controls"]), "stop masks; NOT RENDERABLE")
    if args.out:
        publish(report, args.out)


if __name__ == "__main__":
    main()
