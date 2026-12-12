"""Reconcile direct Type2 -> Type3 -> Type20 Z2D sound keys in the 416 inventory.

The count and interval are read from the record, not from a nearby plausible
float or by filename similarity. No timing is automatically promoted to READY.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import struct
import tempfile
from zipfile import ZipFile

from . import audit_ac0101_native416_evidence as base
from . import extract_gfdirection_scene_group_authority as gd
from . import extract_named_z2d_chunks_from_apk as z2
from .audit_ac0101_native416_evidence import check, load, rows
from .native416_resource_names import motion_hosts
from .build_ac0005_title_audio_revision import verified
from .build_ac4001_standby_material import digest
from .build_native416_authoritative_longform_review_hub import file_sha256, write_json
from .extract_z2d_movie_layer_blend_authority import parse_z2d_header
from .resolve_ac7206_event_audio_authority import VOLUME_BUS, read_sound_divide_values

COVERAGE = "5A5283E2072A62109DFE5F045C41F5AC98D8583C6C0FAC44EA86B2AC72B23516"
EXTRA = {
    "timeline": "46A3065810F1E304881D01B6A3AE5037E50535A651C64B5128B72CEF5D731911",
    "callbacks": "D7C830302197CFEB88679E6E32E5F5C70D1F01E1D9E766ED735ABCD4A538AFD3",
    "requests": "6DF3E226468E1099311CAD3EEA17D64617A9F25C005034958B5B1ED0A9238996",
}
OBSERVED = {
    "ac6004_011": "F1D9C557CDA48B75567E388324103F2F4ED976DF7CEED4F550C2BDFAB8F1E4E5",
    "ac6005_013": "D0DA60F03EEAF597F9B64729C3B0E5FEF70FFCEAA827AF8EB3711FB014E0AEDB",
}


def motion_key(blob, filename, child_frames):
    """Known inline layout only. Count zero is not a frame-zero key."""
    name = filename.encode("ascii")+b"\0"
    start = blob.index(name)
    check(start >= 5 and blob.count(name) == 1 and blob[start-1] == len(name)
          and struct.unpack_from("<I", blob, start-5)[0] == 20, "ambiguous or non-Type20 host")
    pos = ((start+len(name)+3) & ~3)+320
    check(blob[pos-20:pos] == struct.pack("<5I", 0, 0, 6, 0xb0102, 0), "unknown motion schema")
    check(pos+4 <= len(blob), "truncated key count")
    count, = struct.unpack_from("<I", blob, pos)
    if count == 0:
        return None
    check(count == 1 and pos+35 <= len(blob), "multiple or truncated keys")
    fields = struct.unpack_from("<7f", blob, pos+4)
    check(all(f.is_integer() for f in fields), "fractional motion")
    a, b, c, d, e, f, mode = values = list(map(int, fields))
    check(a == c == e and 0 <= a <= f <= min(b, d) and d-c+1 == child_frames and mode in (-1, 0),
          "inconsistent motion triplets")
    return dict(offset=pos+4, fields=values, flags=list(blob[pos+32:pos+35]))


def comparison(legacy, key):
    if key is None:
        return "NO_INLINE_KEY"
    if legacy == "":
        return "RECOVERED_KEY"
    return "SAME_START" if float(legacy) == key["fields"][0] else "DIFFERENT_START"


def crosschecks(paths):
    motion, observed = {}, {}
    for family in ("ac6003", "ac6004", "ac6005"):
        for event, doc in load(verified(paths[family]))["events"].items():
            for cue in doc.get("audio_cues", doc.get("caption_motion_evidence", [])):
                if cue["request_id"]:
                    key = (event, cue["z2d_name"], str(cue["request_id"]))
                    check(key not in motion, "duplicate runtime cue")
                    motion[key] = cue
    for event in OBSERVED:
        manifest = load(verified(paths[event]))
        check(manifest["event"] == event, "runtime event drift")
        for voice in manifest["sound_assets"]:
            observed[event, str(voice["request_id"])] = voice
    return motion, observed


def scan_hosts(scene_names, gdb, starts, routes, families, catalog):
    result = {}
    for i, family in enumerate(scene_names):
        if family not in families:
            continue
        chunk = gdb[starts[i]:starts[i+1]]
        records = gd.parse_group_chunk(chunk)["records"]
        cuts = {t["type3_ordinal"]: t for t in records if t["record_type"] == 3}
        for item in records:
            if item["record_type"] != 2 or (family, item["name"]) not in routes:
                continue
            link, = item["scene_references"]
            rec = cuts[link["type3_ordinal"]]
            start = starts[i]+rec["offset"]
            blob = chunk[rec["offset"]:rec["offset"]+rec["total_size"]]
            for host in motion_hosts(blob):
                if host not in catalog:
                    continue
                check(link["instance_offset_frames"] == rec["scene_start_frame"] == 0
                      and link["target_name"] == rec["name"] == item["name"], "nontrivial parent transform")
                check((start, host) not in result, "multiple reference sites")
                result[start, host] = (family, item["name"], blob, rec["sha256"], rec["frame_count"])
    return result


def build(root):
    folder = root/"native416_review_coverage_v286_20261212"
    summary = dict(path=str(folder/"SUMMARY.json"), sha256=COVERAGE)
    cover = load(verified(summary))
    paths = dict(coverage=summary, families=dict(path=str(folder/"FAMILIES.csv"),
                 sha256="0AB0835F082ABBF3854DCE658EFACCCDB7C448BAF19ED8CD755760396778A1C7"))
    for k in ("binary", "routes", "ac6003", "ac6004", "ac6005"):
        paths[k] = cover["inputs"][k]
    origin = base.paths(root)
    origin["timeline"] = root/"z2d_audio_timeline_v2/event_sound_timeline.csv"
    for k, sha in EXTRA.items():
        paths[k] = dict(path=str(origin[k]), sha256=sha)
    for k, sha in OBSERVED.items():
        path = root/"runtime_event_manifest_sources_v68_ac0911_011_audio_repair_20260806"/k/"event_manifest.json"
        paths[k] = dict(path=str(path), sha256=sha)
    files = {k: verified(v) for k, v in paths.items()}
    motion, observed = crosschecks(paths)
    binary = files["binary"]
    families = {x["family"]: x["state"] for x in rows(files["families"])}
    routes = {(x["base_name"], x["scene_name"]) for x in rows(files["routes"])
              if x["base_name"] in families and x["route_status"] == "ok"}
    requests = base.keyed(rows(files["requests"]), "request_id")
    callbacks = {v["z2d_name"]: v for v in rows(files["callbacks"]) if v["callback_index"] == "0"}
    apk = origin["requests"].parent.parent/"split_InstallTimePack.apk"
    with ZipFile(apk) as pack:
        gb, gi, zb, zi = (pack.read("assets/"+k+".bin") for k in ("gdb", "gdb_add", "z2d", "z2d_add"))
    inputs = {n: digest(b) for n, b in zip(("gdb", "gdb_add", "z2d", "z2d_add"), (gb, gi, zb, zi))}
    names = z2.read_native_relative_name_table(binary, z2.NAME_TABLE_OFFSET, z2.NAME_COUNT)
    scene_names = gd.read_gdb_archive_names(binary)
    starts = struct.unpack("<292I", gi)
    gd.archive_indices(gd.read_scene_group_names(binary), scene_names, starts, gb)
    hosts = scan_hosts(scene_names, gb, starts, routes, families, callbacks)
    timeline = [v for v in rows(files["timeline"]) if v["event_root"] in families]
    _, bus = read_sound_divide_values(binary, {int(x["sound_resource_id"]) for x in timeline})
    sources, chunks, output, other = {}, {}, [], []
    for v in timeline:
        address = int(v["gdb_record_offset_hex"], 16)
        host = v["z2d_name"]
        if (address, host) not in hosts:
            check(v["event_root"] in ("ac8000", "ac8004"), "unaccounted direct host")
            other.append(dict(event=v["event_name"], address=hex(address), host=host,
                              request=v["sound_request_id"], state="NOT_DIRECT_REVIEW_SEPARATELY"))
            continue
        family, event, blob, sha, duration = hosts.pop((address, host))
        check((family, event) == (v["event_root"], v["event_name"])
              and digest(blob) == sha and v["z2d_filename"] == host+".z2d", "host association drift")
        cb = callbacks[host]
        check(all(v[k] == cb[k] for k in ("sound_code_name", "sound_request_id", "sound_resource_id",
                                         "ogg_name", "smz_media", "callback_index", "callback_offset")),
              "timeline versus callback mismatch")
        idx = int(cb["z2d_index"])
        lo, hi = struct.unpack_from("<II", zi, 4*idx)
        chunk = zb[lo:hi]
        check(names[idx] == host and int(cb["z2d_offset"]) == lo and int(cb["z2d_size"]) == len(chunk)
              and chunk.count(b"\x08reqSound\x00") == 1, "wrong named sound chunk")
        request = str(base.callback_id(chunk, cb))
        req = requests[request]
        sid = int(cb["sound_resource_id"])
        check(req["code_name"] == cb["sound_code_name"] and req["first_smz_media"] == cb["smz_media"]
              and int(req["code_name"].split("_")[0]) == sid, "request mismatch")
        header = parse_z2d_header(chunk)
        check(header["filename"] == host+".z2d" and header["frame_rate"] == 30, "unexpected clock")
        chunks[host] = dict(index=idx, sha256=digest(chunk), request=request, callback_offset=cb["callback_offset"])
        if request not in sources:
            ogg = root.parent/"magireco_bili_fulltest_20260603/audio_assets/audio/ogg_raw"/cb["ogg_name"]
            raw = ogg.read_bytes()
            samples = base.ogg_samples(raw)
            check(abs(samples-48*int(cb["sound_duration_ms"])) <= 48, f"audio length drift {request}")
            sources[request] = dict(path=str(ogg), sha256=digest(raw), samples=samples, sound_id=sid,
                                    code=cb["sound_code_name"], bus=VOLUME_BUS[bus[sid]])
        key = motion_key(blob, v["z2d_filename"], header["scene_frame_count"])
        prior = v["absolute_start_frame"]
        fields = key["fields"] if key else []
        runtime = motion.pop((event, host, request), None)
        if runtime:
            check(fields == runtime["runtime_motion_fields"] and key["flags"] == runtime["runtime_motion_flags"]
                  and fields[0] == runtime["event_global_start_frame"], "runtime disagrees with parent key")
        trace = observed.get((event, request))
        if trace:
            check(trace["ogg_name"] == cb["ogg_name"], "runtime voice differs")
        output.append(dict(family=family, event=event, host=host, request=request, sound_id=sid,
                           bus=sources[request]["bus"], type3_sha256=sha, type3_address=hex(address),
                           parent_frames=duration, motion=key, predicted_frame=fields[0] if fields else "",
                           legacy_frame=prior, comparison=comparison(prior, key),
                           runtime_motion_match=bool(runtime), observed_ms=trace["relative_ms"] if trace else "",
                           review_state=families[family], approve=False))
    check(not hosts and not motion, "unreconciled direct hosts or runtime motions")
    counts = dict(Counter(x["comparison"] for x in output))
    check(len(timeline) == 3174 and len(other) == 182 and len(output) == 2992 and len(chunks) == 2014
          and len(sources) == 1547 and counts == {"NO_INLINE_KEY": 4, "RECOVERED_KEY": 16,
                                                "DIFFERENT_START": 31, "SAME_START": 2941},
          "parent inventory drift")
    return dict(schema="native416_direct_callbacks_v1", inputs=paths, apk=str(apk), members=inputs,
                summary=dict(counts=counts, direct=len(output), chunks=len(chunks), requests=len(sources),
                             families=len(set(v["family"] for v in output)), all_families=len(families),
                             events=len(set(v["event"] for v in output)), non_direct=len(other),
                             buses=dict(Counter(v["bus"] for v in output)),
                             motion_matches=sum(v["runtime_motion_match"] for v in output),
                             logged=sum(v["observed_ms"] != "" for v in output)),
                render_permission=False, sources=sources, chunks=chunks, callbacks=output, non_direct=other,
                scope="Only direct route cuts with known callback table. Not an additive audio plan. "
                      "No key != frame zero. No callback != silence. Correlate final mix separately.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = build(args.root)
    print(report["summary"])
    if args.out:
        check(not args.out.exists(), "preserve immutable report")
        with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".direct-") as temp:
            path = Path(temp)
            write_json(path/"DIRECT.json", report)
            check(load(path/"DIRECT.json") == report, "JSON drift")
            for name, items in (("DIRECT", report["callbacks"]), ("NON_DIRECT", report["non_direct"]),
                                ("RECHECK", [v for v in report["callbacks"] if v["comparison"] != "SAME_START"])):
                with (path/f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as out:
                    writer = csv.DictWriter(out, fieldnames=[k for k in items[0] if k != "motion"], extrasaction="ignore")
                    writer.writeheader()
                    writer.writerows(items)
                check(len(rows(path/f"{name}.csv")) == len(items), "CSV drift")
            sums = "".join(f"{file_sha256(p)}  {p.name}\n" for p in sorted(path.iterdir()))
            (path/"SHA256SUMS.txt").write_text(sums, encoding="ascii")
            print(sums)
            path.rename(args.out)


if __name__ == "__main__":
    main()
