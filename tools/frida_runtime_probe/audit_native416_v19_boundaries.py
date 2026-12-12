"""Verify the v19 delta independently and pin two non-renderable families."""
import argparse
from pathlib import Path
import re
import struct
from zipfile import ZipFile

import numpy as np

from . import build_ac4913_countdown as edit
from .audit_ac0101_native416_evidence import check, load, ogg_samples
from .build_ac0005_title_audio_revision import audio, verified
from .build_ac4001_standby_material import rows, digest, decode, gd
from .build_native416_authoritative_longform_review_hub import file_sha256, write_json

PACKAGE = "55C0E17AAF74F94B6DBA4EE5FF9BED9AFFA27B18383291911D3E776351D2E068"
OLD = "B4DA38EAD2330D602FBD4A1FBCBA868D78B7D0CA5CEF2CEA2DC6D02D232E10E9"
INDEX = "AB414DBEA5613F9C685DEEBB0390E3AF3E4A178A22727FA1BA96DE5FBC35548C"
GROUP = "A0564642CE00B40314D494FD451A06615E282EF87B1FB20FE3F9ACE0A92B7634"
QUARANTINE = {"ac6003", "ac6004", "ac6005", "ac0921", "ac7204"}


def compare(current, previous):
    check(len(previous) == len({v["sha256"] for v in previous}) == 78
          and len(current) == len({v["sha256"] for v in current}) == 79
          and len({v["family"] for v in current}) == 35, "review counts")
    def key(v):
        return v["family"], v["edition"], v["sha256"], v["primary_review"]
    check({key(v) for v in current if v["family"] != "ac4913"} == {key(v) for v in previous},
          "v18 media or edition changed")
    primaries = [v for v in current if v["primary_review"]]
    check(len(primaries) == len({v["family"] for v in primaries}) == 35
          and not {v["family"] for v in current} & (QUARANTINE | {"ac4006", "ac6002"})
          and all(v["automatic_qa"] == "PASSED" and v["audio_profile"] in {"no_bgm", "silent"}
                  for v in current), "status or quarantine leak")
    return sum(float(v["duration_seconds"]) for v in primaries)


def published(root, plan):
    current = root/"manual_review_native416_authoritative_longforms"/"CURRENT_REVIEW"
    releases = current.resolve().parent
    old = releases/"authority_v18_34families_20261212"/"HUMAN_REVIEW_INDEX.json"
    index = current/"HUMAN_REVIEW_INDEX.json"
    check(current.resolve() == releases/"authority_v19_35families_20261212"
          and file_sha256(index) == INDEX and file_sha256(old) == OLD, "wrong release")
    items = load(index)
    seconds = compare(items, load(old))
    paths = set()
    for row in items:
        path = current/Path(row["review_file"]).relative_to(current.resolve())
        check(path.samefile(row["source_file"]) and file_sha256(path) == row["sha256"], "hardlink drift")
        paths.add(path)
    check(paths == set(current.rglob("*.mp4")), "unindexed MP4")
    item, = (r for r in items if r["family"] == "ac4913")
    proof = load(Path(plan["out"])/"PRODUCTION_VERIFICATION.json")
    check(proof["media"][0]["sha256"] == item["sha256"], "release/production mismatch")
    pixels = np.frombuffer(decode(Path(item["review_file"])), np.uint8).reshape((619, 232, 416))
    cuts = {edit.COMMON: 0, **{x["host"]: x["interval"][0] for x in proof["evidence"]["edits"]}}
    checks = {}
    for host, h in proof["evidence"]["hosts"].items():
        for name, (a, b) in zip(h["movies"], h["intervals"], strict=True):
            src, = (v for v in plan["sources"] if v["name"] == name)
            ref = np.frombuffer(decode(verified(src)), np.uint8).reshape(b-a, 232, 416).astype(np.int16)
            segment = pixels[cuts[host]+a:cuts[host]+b]
            error, inverted = (float(np.abs(x-segment).mean()) for x in (ref, ref[:, ::-1]))
            check(error < 8 and inverted > 3*error, "orientation mismatch")
            checks[name] = dict(start=cuts[host]+a, frames=b-a, luma_mae=error, inverted_mae=inverted)
    check(len(checks) == 7 and sum(x["frames"] for x in checks.values()) == 510, "incomplete comparison")
    return dict(previous_index_sha256=OLD, index_sha256=INDEX, primaries_seconds=seconds,
                hardlinks=79, unchanged=78, first_pass=checks)


def check_counter(apk, files):
    routes = sorted((r for r in rows(files["routes"]) if r["base_name"] == "ac4006"),
                    key=lambda r: int(r["row_index"]))
    with ZipFile(apk) as arc:
        starts = struct.unpack("<292I", arc.read("assets/gdb_add.bin"))
        group = arc.read("assets/gdb.bin")[starts[110]:starts[111]]
    check(digest(group) == GROUP and gd.read_scene_group_names(files["binary"])[110] == "ac4006",
          "wrong result group")
    parsed = gd.parse_group_chunk(group)
    edges = [r for r in rows(files["edges"]) if r["family_root"] == "ac4006"]
    catalog = {r["official_name"]: r for r in rows(files["catalog"]) if r["group"] == "ac4006"}
    proof, covered = [], []
    check(len(routes) == len(parsed["type2_presentations"]) == 7, "missing result")
    for i, route in enumerate(routes):
        scene = route["scene_name"]
        parent, = (q for q in parsed["type2_presentations"] if q["name"] == scene)
        link, = parent["scene_references"]
        rec = parsed["type3_records"][link["type3_ordinal"]]
        check((route["kind"], route["row_index"], route["selector_raw"]) == ("110", str(i), "5")
              and rec["name"] == link["target_name"] == scene and link["instance_offset_frames"] == 0,
              "result scene")
        blob = group[rec["offset"]:rec["offset"]+rec["total_size"]]
        hosts = [n.decode() for n in re.findall(rb"([A-Za-z0-9_]+)\.z2d\x00", blob)]
        check(hosts[1:5] == ["ac4006_AT_end_"+n for n in ("all_null", "tx_total", "tx_mai", "tx_g")],
              "counter bindings changed")
        movies = []
        for edge in edges:
            if edge["z2d_name"] == hosts[0]:
                name = edge["dgm_name"]
                src = catalog[name]
                canvas = [int(src["width"]), int(src["height"])]
                check(canvas == ([512, 416] if hosts[5:] else [416, 232]), "mixed canvas")
                covered.append(name)
                movies.append(dict(movie=name, frames=int(src["frame_count"]), canvas=canvas))
        check(movies, "no background")
        proof.append(dict(scene=scene, code=route["code_ascii_le"], frames=rec["frame_count"],
                          hosts=hosts, backgrounds=movies))
    check(len(covered) == len(catalog) == 9 and set(covered) == set(catalog), "incomplete result mapping")
    return dict(group_sha256=GROUP, cells=proof, status="HOLD_LAYER_VALUES_AND_ENDING_COMPOSITION",
                next_action="Bind counter inputs, digit transforms, mixed canvas and ac9913 sub-scenes; no concat.")


def pcm_facts(pcm):
    check(pcm.ndim == 2 and pcm.shape[1] == 2 and np.isfinite(pcm).all(), "bad decode")
    used = np.flatnonzero(np.any(pcm != 0, axis=1))
    check(len(used), "silent source")
    end = int(used[-1])+1
    return dict(samples=len(pcm), last_nonzero=end-1, trailing_zero_samples=len(pcm)-end,
                sha256=digest(pcm.astype("<f4", copy=False)))


def check_duration(root, apk, files):
    package = root/"native416_package_audio_v269_20261212"/"PACKAGE_AUDIO_AUDIT.json"
    check(file_sha256(package) == PACKAGE, "different package")
    evidence = load(package)
    now = root/"native416_review_coverage_v305_20261212"
    for filename in ("EVENT_COMPONENTS.csv", "OGG_SOURCES.json"):
        check(file_sha256(Path(evidence["ledger"])/filename) == file_sha256(now/filename), "different join")
    data = evidence["records"]
    request = data["2132"]
    check(len(data) == 858 and evidence["duration_outliers"] == [2132], "duration outliers changed")
    leaves = list(rows(now/"EVENT_COMPONENTS.csv"))
    target = [x for x in leaves if x["event"] == "ac6002_016"]
    check([(t["parent_request"], t["request"], t["disposition"]) for t in target] ==
          [("2134", "2132", "BLOCK_DURATION"), ("2134", "225", "EXCLUDE_BGM")], "duration gate changed")
    _, requests, _ = edit.read_tables(apk, files["reqdata"])
    related = []
    with ZipFile(apk) as arc:
        raw = arc.read("assets/zg_snd_request_tbl.bin")
    for r in rows(files["reqdata"]):
        if r["fade_extra_hex"] != "00000000A00F000001000000":
            continue
        pos = int(r["reqdata_offset_hex"], 16)
        p = int(r["request_id"])
        check(struct.unpack_from("<III", raw, pos+96) == (0, 4000, 1)
              and requests[p][int(r["reqdata_index"])][2] == 4, "fade record drift")
        se, = (t for t in leaves if t["parent_request"] == str(p) and t["bus"] == "SE")
        related.append(dict(event=se["event"], parent=p, se=int(se["request"]), offset=hex(pos),
                            delay_ms=int(r["u32_03"]), delta=data[se["request"]]["duration_delta_samples"]))
    check(len(related) == 13 and [t["parent"] for t in related if abs(t["delta"]) > 96] == [2134]
          and [(x[2], x[3], x[20]) for x in requests[2134]] ==
          [(4, 10000, 2134), (1, 0, 2132), (1, 14520, 225)], "fade comparison drift")
    row, = (v for v in rows(Path(evidence["smz_map"])) if int(v["chunk_index"]) == request["smz_index"])
    with Path(evidence["smz"]).open("rb") as stream:
        stream.seek(int(row["offset"]))
        block = stream.read(int(row["size"]))
    header = struct.unpack_from("<8I", block)
    check(digest(block) == request["smz_sha256"] and header[0] == 3296004 and header[5] == 2,
          "SMZ drift")
    ogg = verified(load(now/"OGG_SOURCES.json")[request["ogg"]])
    facts = pcm_facts(audio(ogg))
    check(ogg_samples(ogg.read_bytes()) == request["packed"]["samples"] == facts["samples"] == 499681
          and file_sha256(ogg) == request["packed"]["sha256"] and facts["last_nonzero"] == 355263,
          "unexpected package audio")
    return dict(status="BLOCK_DURATION", package_sha256=PACKAGE, controls=related, pcm=facts,
                nominal_ms=request["request_ms"], smz_minus_ogg_samples=header[0]//4-facts["samples"],
                next_action="Resolve 9515 decoder and stop, and control target; never pad or stretch the source.")


def audit(root):
    check(file_sha256(edit.PLAN) == edit.PLAN_SHA, "source plan drift")
    plan = load(edit.PLAN)
    apk = Path(plan["apk"])
    files = {k: verified(plan["inputs"][k]) for k in ("binary", "catalog", "routes", "edges", "reqdata")}
    return dict(schema="v19_review_boundaries_v1", production_allowed=False, human_approval=False,
                plan_sha256=edit.PLAN_SHA, release=published(root, plan), ac4006=check_counter(apk, files),
                ac6002_016=check_duration(root, apk, files))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    report = audit(args.root)
    if args.out:
        args.out.mkdir(exist_ok=False)
        path = args.out/"BOUNDARIES.json"
        write_json(path, report)
        check(load(path) == report, "failed to reopen boundary audit")
        checksum = file_sha256(path)
        (args.out/"SHA256SUMS.txt").write_text(f"{checksum}  {path.name}\n", encoding="ascii")
        print(checksum)
    print("Verified 79 links, 78 unchanged; all 510 primary frames; HOLD ac4006 and ac6002_016")
