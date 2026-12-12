"""Conservation audit: every 416x232 package movie, including non-ac names.

The edge graph is evidence of references, NOT proof of screen visibility,
timeline order, equivalence of sequences, or permission to promote a family.
"""
from collections import Counter, defaultdict
from contextlib import ExitStack
from pathlib import Path
import argparse
import csv
import json
import re
import struct
import tempfile
from zipfile import ZipFile

import numpy as np

from . import build_ac4001_standby_material as media
from .audit_ac0101_cut_coverage import elementary, decode
from .native416_resource_names import z2d_sites
from .audit_ac0101_native416_evidence import check, load
from .build_ac0005_title_audio_revision import verified
from .build_ac4913_countdown import PLAN, PLAN_SHA
from .build_native416_authoritative_longform_review_hub import file_sha256, write_json, read_plan
from .build_native416_static_source_universe import scan_exact_z2d_archive
from .audit_native416_v19_boundaries import QUARANTINE

FAMILIES = "2C64FA8CD073A10B9F41F1C32F26CDB140F3058AA4500FD78F1390737F20F376"
HUB = "B73BBB7B38179DF9D5AFD31E9BDF98F34D8B13007900CDA201BEE6B7E0BFDC94"
PATCH_INDEX = "A823C0B970C5A11E1EB8E1EC2F2D7B826DFB34C92A266610FC4EDA4707A36368"
SCRIPTS = {
    "gdb": "641C1B98353BF01365394F25E8B038A22B5F479AED0B536C88CC79AA0C9349D1",
    "gdb_add": "37C62FA440A8D3CE528FEC479946C615F2F0E5158E5B32557C328AFC9C0D939A",
}
FALSE_REF = "0ac6004_at_hat_battle_uwatsuruno_title_sub_lv"


def graph(apk, binary, catalog, edge_file):
    chunks, edges, _ = scan_exact_z2d_archive(binary, apk, catalog)
    previous = list(media.rows(edge_file))
    ghost, = (r for r in previous if r["dgm_name"] == FALSE_REF)
    check(len(chunks) == 12083 and len(edges) == 11046 and ghost["compiled_table_present"] == "False"
          and ghost["z2d_name"] == "ac6004_sub_bg", "inventory size or legacy false edge")
    check([{k: str(v) for k, v in e.items()} for e in edges] == [r for r in previous if r != ghost],
          "different Z2D media bindings")
    errors = [c["z2d_name"] for c in chunks if c["header_status"] != "PASS"]
    check(len(errors) == 24, "recheck Z2D failures")
    with ZipFile(apk) as pack:
        gb, gi = (pack.read("assets/"+k+".bin") for k in SCRIPTS)
    check([media.digest(gb), media.digest(gi)] == list(SCRIPTS.values()), "different GDB")
    starts = struct.unpack("<292I", gi)
    check(starts[-1] == len(gb) and not any(m in catalog for m in
          (n.decode() for n in re.findall(rb"([A-Za-z0-9_]+)\.dgm\x00", gb)) if
          catalog[m]["width"] == "416" and catalog[m]["height"] == "232"), "direct GDB movie needs review")
    groups = media.gd.read_gdb_archive_names(binary)
    media.gd.archive_indices(media.gd.read_scene_group_names(binary), groups, starts, gb)
    hosts, declared, special = defaultdict(set), defaultdict(set), []
    old_hosts, corrections, sites = set(), [], Counter()
    for i, (start, end) in enumerate(zip(starts, starts[1:])):
        data = gb[start:end]
        if groups[i] == "project":
            # GDP is not a scene. The final GDB entry, ZKK, is a real group.
            check(b".z2d" not in data and b".dgm" not in data, "inspect nonstandard GDB entries")
            special.append(dict(index=i, size=len(data), sha256=media.digest(data)))
            continue
        chunk = media.gd.parse_group_chunk(data)
        for rec in chunk["records"]:
            typ = rec["record_type"]
            if typ not in (1, 3):
                continue
            block = data[rec["offset"]:rec["offset"]+rec["total_size"]]
            legacy = list(re.finditer(rb"([A-Za-z0-9_]+)\.z2d\x00", block))
            for old, (ref, pos, _) in zip(legacy, z2d_sites(block, motion=typ == 3), strict=True):
                sites[str(typ)] += 1
                if typ == 3:
                    old_hosts.add(old[1].decode())
                    hosts[ref].add(f"{i}:{rec['name']}")
                else:
                    declared[ref].add(groups[i])
                if old[1].decode() != ref:
                    corrections.append(dict(group=i, record_type=typ, cut=rec.get("name", ""),
                                            offset=start+rec["offset"]+pos, size=block[pos-1],
                                            legacy=old[1].decode(), host=ref))
    check(sites == {"1": 19817, "3": 32193} and sum(sites.values()) == gb.count(b".z2d\x00")
          and len(corrections) == 117 and sum(v["record_type"] == 3 for v in corrections) == 54,
          "unaccounted references")
    refs = defaultdict(list)
    for edge in edges:
        refs[edge["dgm_name"]].append(edge["z2d_name"])
    return refs, hosts, declared, old_hosts, dict(gdb_nonstandard=special, header_errors=errors,
                                      sites=dict(sites), corrected=corrections, removed_edge=ghost,
                                      gdb_sha256=SCRIPTS, named_type3_hosts=len(hosts))


def fingerprint(raw):
    check(raw.startswith(b"CRID"), "missing package header")
    streams = elementary(raw)
    color, alpha = (media.digest(streams[k]) for k in (b"@SFV", b"@ALP"))
    return dict(raw_sha256=media.digest(raw), color_sha256=color, alpha_sha256=alpha,
                visual_sha256=media.digest(bytes.fromhex(color+alpha)))


def scan(plan, catalog, binary):
    names, _ = media.extract_filename_table(binary)
    main = Path(plan["cri"])
    patch = main.parent.parent/"Unpacked_patch"/"cri2.bin"
    patch_add = patch.with_name("cri2_add.bin")
    check(file_sha256(patch_add) == PATCH_INDEX, "different patch index")
    sources = {"main": (main, verified(plan["inputs"]["index"]), 0, 5202),
               "patch": (patch, patch_add, 5202, 2599)}
    output = {}
    check(len(names) == len(catalog) == 7801, "wrong CRI table")
    with ExitStack() as stack:
        opened = {}
        for package, (movie, index, base, size) in sources.items():
            idx = media.cri.read_offsets(movie, index)
            check(len(idx) == size+1, "unexpected offset count")
            opened[package] = (stack.enter_context(movie.open("rb")), idx, base)
        for name, row in catalog.items():
            global_id = int(row["global_index"])
            fh, idx, base = opened[row["package"]]
            key = int(row["package_index"])
            check(names[global_id] == name and base+key == global_id and row["media_open_status"] == "PASS",
                  "compiled index or probe drift")
            if (row["width"], row["height"]) != ("416", "232"):
                continue
            path = Path(row["durable_media_path"])
            check(path.drive.upper() == "D:" and row["frame_rate"] == "30/1" and int(row["frame_count"]) > 0,
                  "non-durable or non-native video")
            a, b = media.cri.slice_bounds(idx, key)
            fh.seek(a)
            raw = fh.read(b-a)
            check(len(raw) == b-a, "truncated USM")
            output[name] = dict(name=name, identity=f"{row['package']}:{key}", global_index=global_id,
                                owner=row["group"], frames=int(row["frame_count"]), offset=a, size=b-a,
                                **fingerprint(raw), path=str(path), mp4_sha256=file_sha256(path))
    check(len(output) == len({x["identity"] for x in output.values()}) == 3040, "missing native source")
    return output


def alias_proof(row, by_picture, refs):
    names = by_picture[row["visual_sha256"]]
    linked = sorted(x["name"] for x in names if refs.get(x["name"]))
    return dict(other_picture_members=sorted(x["name"] for x in names if x["name"] != row["name"]),
                same_usm=sorted(x["name"] for x in names if x["name"] != row["name"]
                                and row["raw_sha256"] == x["raw_sha256"]),
                linked_picture_candidates=linked)


def reviewed_sources(groups, output):
    """Only these two v94 singletons have the verified direct source-ID contract."""
    by_key = {v["identity"]: v for v in output.values()}
    selected, proofs = {}, {}
    for family, count in (("ac8005", 7), ("ac7118", 45)):
        group, = (g for g in groups if g["family"] == family)
        ev = load(verified(group["evidence"]))
        artifact, = group["media"]
        check(ev["outputs"][0]["sha256"] == artifact["sha256"] and verified(artifact).is_file(),
              "wrong earlier candidate")
        proposal = PLAN.parent/Path(ev["plan_path"]).name
        check(file_sha256(proposal) == ev["plan_file_sha256"].upper(), "earlier manifest drift")
        earlier = load(proposal)
        check(earlier["family"] == family and earlier["expected_unique_source_count"] == count, "contract")
        edition, = earlier["editions"]
        check(len(edition["sources"]) == count, "wrong number of earlier sources")
        for source in edition["sources"]:
            key, = source["source_identities"]
            row = by_key[key]
            check(row["owner"] == family and row["mp4_sha256"] == source["sha256"]
                  and row["frames"] == source["video_frames"] and key not in selected, "old source mismatch")
            selected[key] = source["event"]
        proofs[family] = dict(plan=str(proposal), sha256=file_sha256(proposal), evidence=group["evidence"],
                              source_count=count, media_sha256=artifact["sha256"])
    return selected, proofs


def hold_reason(item, states):
    # A missing edge is not proof of dead content. A match does not bind sound.
    if item["owner"] in QUARANTINE:
        return "QUARANTINE"
    if item["selected_event"]:
        return "V94_DIRECT_SOURCE"
    if item["same_usm_selected"]:
        return "V94_SAME_USM_NOT_ANOTHER_CLIP"
    if not item["hosts"]:
        if set(item["same_usm"]) & set(item["linked_picture_candidates"]):
            return "IDENTICAL_USM_HAS_NAMED_EDGE"
        if item["linked_picture_candidates"]:
            return "IDENTICAL_PICTURE_CHECK_SOUND"
        return "NO_NAMED_EDGE_CHECK_DYNAMIC_OR_UNUSED"
    if not item["type3"]:
        return "HOST_WITHOUT_DIRECT_TYPE3_CHECK_NESTING_OR_SELECTION"
    if item["owner"] in {"ac7118", "ac8005"}:
        return "OTHER_HOST_OR_MISSING_FROM_V94_CHECK_CONTEXT"
    if item["owner"] not in states:
        return "SHARED_EFFECT_CHECK_CALLER"
    return "NAMED_EDGE_ONLY_NOT_A_TIMELINE"


def recoveries(films, groups):
    recovered = [v for v in films.values() if v["recovered_parent"]]
    check(Counter(t["owner"] for t in recovered) ==
          {"ac0912": 36, "ac1103": 4, "ac1104": 7, "ac5102": 1}, "parent corrections")
    proof = {}
    for family, event in (("ac1103", "ac1103_013"), ("ac1104", "ac1104_017")):
        group, = (g for g in groups if g["family"] == family)
        record = verified(group["evidence"])
        root = record.parent
        timeline = root/(family+"_exhaustive_full_no_bgm_editions_v1")/"manifests/family_editions_manifest.json"
        render = root/"_event_clean_visuals"/event/"render_manifest.json"
        family_doc, render_doc = load(timeline), load(render)
        snap = {r["sha256"] for r in family_doc["source_snapshots"]}
        interval, = (s for s in family_doc["timeline"] if s["event"] == event)
        check(render_doc["status"] == render_doc["qa"]["status"] == "passed"
              and render_doc["event"] == event and file_sha256(render) in snap
              and file_sha256(Path(render_doc["output"])) == render_doc["output_sha256"] in snap
              and family_doc["status"] == "AUTOMATED_QA_PASSED"
              and [x["sha256"] for x in group["media"]] == [x["sha256"] for x in load(record)["media"]]
              and all(verified(x).is_file() and x["frame_count"] == interval["end_frame"]
                      for x in group["media"]), "unbound prior render")
        clips = []
        for v in recovered:
            if v["owner"] != family:
                continue
            drawn, = (q for q in render_doc["source_composition_contract"]["clips"] if q["dgm_name"] == v["name"])
            bound, = (q for q in render_doc["source_clips"] if q["dgm_name"] == v["name"])
            frames = drawn.get("source_frame_count")
            if frames is None:
                check(family == "ac1103" and drawn["interval_confidence"] == "runtime_verified_composition_plan",
                      "missing source frame count")
                frames = round((drawn["event_end_ms"]-drawn["event_start_ms"])*30/1000)
            check(bound["source_sha256"] == drawn["source_sha256"] == v["mp4_sha256"]
                  and frames == v["frames"] and drawn["event_end_ms"] > drawn["event_start_ms"]
                  and any(ref.endswith(":"+event) for ref in v["type3"]), "recovered source not in review")
            clips.append(dict(name=v["name"], digest=v["mp4_sha256"], start_ms=drawn["event_start_ms"],
                              end_ms=drawn["event_end_ms"]))
        proof[event] = dict(timeline=str(timeline), sha256=file_sha256(timeline), interval=interval, clips=clips,
                            render_sha256=file_sha256(render), evidence=group["evidence"])
    return proof


def collisions(films, plan):
    """MP4 outputs without alpha cannot define source identity."""
    shared = defaultdict(list)
    for row in films.values():
        shared[row["mp4_sha256"]].append(row)
    result = []
    main = Path(plan["cri"])
    paths = {"main": main, "patch": main.parent.parent/"Unpacked_patch"/"cri2.bin"}
    for key, group in shared.items():
        by_raw = {v["raw_sha256"]: v for v in group}
        if len(by_raw) == 1:
            continue
        check(len(by_raw) == 2 and len({r["color_sha256"] for r in group}) == 1,
              "unknown kind of MP4 collision")
        decoded = []
        for raw_hash, row in by_raw.items():
            with paths[row["identity"].split(":")[0]].open("rb") as stream:
                stream.seek(row["offset"])
                data = stream.read(row["size"])
            check(media.digest(data) == raw_hash, "package changed")
            alpha = decode(elementary(data)[b"@ALP"], "gray")
            decoded.append(np.frombuffer(alpha, np.uint8).reshape(row["frames"], 416*232))
        check(decoded[0].shape == decoded[1].shape, "alpha length disagreement")
        changed = decoded[0] != decoded[1]
        result.append(dict(mp4=key, names=[r["name"] for r in group], distinct_raw=list(by_raw),
                           alpha_hashes=[media.digest(v) for v in decoded],
                           different_frames=int(np.count_nonzero(changed.any(axis=1))),
                           different_pixels=int(changed.sum())))
    check(len(result) == 4, "review new alpha collisions")
    return result


def audit(root):
    check(file_sha256(PLAN) == PLAN_SHA, "source plan drift")
    plan = load(PLAN)
    catalog_file, binary, edges = (verified(plan["inputs"][k]) for k in ("catalog", "binary", "edges"))
    hub = PLAN.parent/"native416_authoritative_longform_review_hub_v19_20261212.json"
    ledger = root/"native416_review_coverage_v305_20261212"/"FAMILIES.csv"
    check(file_sha256(ledger) == FAMILIES and file_sha256(hub) == HUB, "wrong review delta")
    states = {q["family"]: q["state"] for q in media.rows(ledger)}
    check(len(states) == 116 and {f for f, s in states.items() if s == "QUARANTINED"} == QUARANTINE,
          "family count or isolation changed")
    catalog = {r["official_name"]: r for r in media.rows(catalog_file)}
    refs, hosts, declared, legacy, details = graph(Path(plan["apk"]), binary, catalog, edges)
    films = scan(plan, catalog, binary)
    groups = read_plan(hub)["groups"]
    selected, proofs = reviewed_sources(groups, films)
    pictures = defaultdict(list)
    for item in films.values():
        pictures[item["visual_sha256"]].append(item)
    for name, item in films.items():
        item.update(alias_proof(item, pictures, refs))
        item["hosts"] = sorted(refs[name])
        item["type3"] = sorted({slot for h in refs[name] for slot in hosts[h]})
        item["recovered_parent"] = bool(item["type3"]) and not legacy.intersection(refs[name])
        item["declared_by"] = sorted({slot for h in refs[name] for slot in declared[h]})
        item["selected_event"] = selected.get(item["identity"], "")
        item["same_usm_selected"] = sorted(alias for alias in item["same_usm"]
                                           if films[alias]["identity"] in selected)
        item["owner_state"] = states.get(item["owner"], "NOT_AC_NAMED")
        item["disposition"] = hold_reason(item, states)
    missing = [v for v in films.values() if not v["hosts"]]
    unnamed = [v for v in films.values() if v["owner"] not in states]
    check(len(unnamed) == 7 and len(missing) == 79 and len(pictures) == 2939, "scope changed")
    check(all((r["owner"] == "AT" and len(r["same_usm"]) == 1
               and films[r["same_usm"][0]]["owner"] == "ac4906" and films[r["same_usm"][0]]["type3"])
              or (r["owner"] == "EF" and all(h.startswith("ac0903_") for h in r["hosts"])
                  and r["type3"]) for r in unnamed), "revisit non-family sources")
    summary = dict(schema="native416_source_bindings_v3", render_allowed=False, human_approval=False,
                   recovered_presentations=recoveries(films, groups), alpha_collisions=collisions(films, plan),
                   scope="Package and elementary payload hashes; exact picture pair does not imply identical playback.",
                   plan_sha256=PLAN_SHA, hub_sha256=HUB, family_sha256=FAMILIES, catalog=str(catalog_file),
                   patch_index_sha256=PATCH_INDEX, reviewed_sources=proofs, **details,
                   native_sources=len(films), payload_bytes=sum(t["size"] for t in films.values()),
                   unique_raw=len({t["raw_sha256"] for t in films.values()}),
                   unique_mp4=len({t["mp4_sha256"] for t in films.values()}),
                   unique_pictures=len(pictures), shared_picture_groups=sum(len(g) > 1 for g in pictures.values()),
                   picture_counts_by_multiplicity=dict(Counter(str(len(g)) for g in pictures.values())),
                   no_edge=len(missing), no_edge_states=dict(Counter(t["disposition"] for t in missing)),
                   no_edge_review_owner=dict(Counter(t["owner"] for t in missing
                                                     if t["owner_state"] == "HUMAN_PLAYBACK_REQUIRED")),
                   dispositions=dict(Counter(t["disposition"] for t in films.values())),
                   direct_type3=sum(bool(t["type3"]) for t in films.values()))
    return summary, list(films.values())


def persist(out, summary, data):
    check(not out.exists(), "immutable report already exists")
    with tempfile.TemporaryDirectory(dir=out.parent, prefix="source_binding_check_") as tmp:
        stage = Path(tmp)/"report"
        stage.mkdir()
        names = ["ALL_SOURCES.csv", "NO_DIRECT_EDGE.csv", "REVIEW_SCOPE_CHECK.csv", "ALIASES.csv",
                 "RECOVERED_PARENTS.csv"]
        flagged = [v for v in data if v["owner_state"] == "HUMAN_PLAYBACK_REQUIRED" and
                   (not v["type3"] or v["owner"] in {"ac8005", "ac7118"} and not v["selected_event"])]
        for filename, records in zip(names, (data, [v for v in data if not v["hosts"]], flagged,
                                            [v for v in data if v["other_picture_members"]],
                                            [v for v in data if v["recovered_parent"]]), strict=True):
            with (stage/filename).open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=data[0].keys())
                writer.writeheader()
                for r in records:
                    writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, list) else v
                                     for k, v in r.items()})
            check(len(list(media.rows(stage/filename))) == len(records), "reopen incomplete inventory")
        write_json(stage/"SUMMARY.json", summary)
        check(load(stage/"SUMMARY.json") == summary, "summary round trip")
        with (stage/"SHA256SUMS.txt").open("x", encoding="ascii") as stream:
            for name in names+["SUMMARY.json"]:
                stream.write(f"{file_sha256(stage/name)}  {name}\n")
        stage.rename(out)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    result, entries = audit(args.root)
    for field in ("native_sources", "unique_raw", "unique_mp4", "unique_pictures", "shared_picture_groups",
                  "no_edge_states", "no_edge_review_owner", "dispositions", "direct_type3"):
        print(field, result[field])
    if args.out:
        persist(args.out, result, entries)
        print(file_sha256(args.out/"SUMMARY.json"))
